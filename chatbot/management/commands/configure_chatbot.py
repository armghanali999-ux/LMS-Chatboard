import getpass
import os
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from chatbot.services import ChatbotError, call_ai


CHATBOT_DEFAULTS = {
    "CHATBOT_PROVIDER": "openai_compatible",
    "CHATBOT_API_URL": "https://api.groq.com/openai/v1/chat/completions",
    "CHATBOT_MODEL": "openai/gpt-oss-20b",
}

MISTRAL_DEFAULTS = {
    "CHATBOT_PROVIDER": "openai_compatible",
    "CHATBOT_API_URL": "https://api.mistral.ai/v1/chat/completions",
    "CHATBOT_MODEL": "mistral-small-latest",
}


def update_env_file(path, updates):
    """Update selected keys while preserving unrelated local configuration."""
    env_path = Path(path)
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    remaining = dict(updates)
    output = []

    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                output.append(f"{key}={remaining.pop(key)}")
                continue
        output.append(line)

    if output and output[-1].strip():
        output.append("")
    output.extend(f"{key}={value}" for key, value in remaining.items())
    env_path.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")


class Command(BaseCommand):
    help = "Securely validate and save the local AI chatbot configuration."

    def add_arguments(self, parser):
        parser.add_argument(
            "--runserver",
            action="store_true",
            help="Start the Django development server after successful configuration.",
        )
        parser.add_argument(
            "--use-environment",
            action="store_true",
            help="Use CHATBOT_API_KEY already set in the current terminal instead of prompting.",
        )
        parser.add_argument(
            "--model",
            default=CHATBOT_DEFAULTS["CHATBOT_MODEL"],
            help="Groq chat model to validate and save (default: openai/gpt-oss-20b).",
        )
        parser.add_argument(
            "--mistral",
            action="store_true",
            help="Configure the Mistral API endpoint and mistral-small-latest model.",
        )

    def handle(self, *args, **options):
        if options["use_environment"]:
            api_key = os.environ.get("CHATBOT_API_KEY", "").strip()
            if not api_key:
                raise CommandError("CHATBOT_API_KEY is not set in this PowerShell window.")
            self.stdout.write("Using CHATBOT_API_KEY from the current PowerShell window.")
        else:
            api_key = getpass.getpass("Paste your Groq API key (input is hidden): ").strip()

        if len(api_key) >= 2 and api_key[0] == api_key[-1] and api_key[0] in {'"', "'"}:
            api_key = api_key[1:-1].strip()
        if not api_key:
            raise CommandError("No API key was entered; nothing was changed.")

        defaults = MISTRAL_DEFAULTS if options["mistral"] else CHATBOT_DEFAULTS
        model = defaults["CHATBOT_MODEL"] if options["mistral"] else options["model"]
        values = {**defaults, "CHATBOT_MODEL": model, "CHATBOT_API_KEY": api_key}
        for key, value in values.items():
            os.environ[key] = value
            setattr(settings, key, value)

        provider_name = "Mistral" if options["mistral"] else "Groq"
        self.stdout.write(f"Testing the key with {provider_name}...")
        try:
            response = call_ai([{"role": "user", "content": "Reply with exactly OK"}])
        except ChatbotError as exc:
            raise CommandError(f"Configuration was not saved: {exc.user_message}") from exc
        if not response:
            raise CommandError("Configuration was not saved because the provider returned no response.")

        update_env_file(settings.BASE_DIR / ".env", values)
        self.stdout.write(self.style.SUCCESS("Chatbot configuration tested and saved to local .env."))
        if options["runserver"]:
            self.stdout.write(self.style.SUCCESS("Starting Django at http://127.0.0.1:8000/"))
            # Avoid the autoreloader re-running this parent command and prompting
            # for the secret a second time.
            call_command("runserver", use_reloader=False)
        else:
            self.stdout.write("Start the application with: python manage.py runserver")

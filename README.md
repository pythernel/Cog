# Cog

Terminal AI agent — Claude Code equivalent powered by Google Gemini (free API).

```
cog "explain this codebase"
cog "refactor the auth module to use async"
cog "find and fix the bug in the parser"
```

No installation required. One Python script, one API key.

---

### Setup

1. Get a Gemini API key for free at [aistudio.google.com](https://aistudio.google.com/apikey)
2. Set it as an environment variable:

```powershell
$env:GOOGLE_API_KEY="your-key-here"
```

3. Run:

```powershell
python cog.py
```

---

### Features

- **Read files** — view file contents with line numbers
- **Write files** — create or overwrite files
- **Edit files** — find and replace exact text (like opencode)
- **Run commands** — execute shell commands and see output
- **Search code** — glob patterns and grep regex
- **Directory listing** — explore project structure
- **1M token context** — can handle entire codebases

### Example

```
> find all TODO comments in the project
> read src/main.py to understand the entry point
> add input validation to the login function
> run python -m pytest to verify the fix
```

---

### Requirements

- Python 3.9+
- `google-genai` library: `pip install google-genai`
- Windows or Unix

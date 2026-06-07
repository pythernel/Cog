#!/usr/bin/env python3
"""
Cog — terminal AI agent powered by Google Gemini
"""
import os
import sys
import json
import subprocess
import glob as glob_mod
import re
from pathlib import Path
from datetime import datetime

try:
    import readline
    HAS_READLINE = True
except ImportError:
    HAS_READLINE = False

HISTORY_FILE = Path.home() / ".cog_history"
TOOL_TIMEOUT = 120
SYSTEM_PROMPT = """You are Cog, a terminal AI agent. You help users with software engineering tasks.

You have access to tools that let you read, write, and edit files, run commands, and search code.

Rules:
- Be concise and direct
- When editing files, show the change you made
- Run tests after making changes when relevant
- Use the correct path separators for the OS (Windows uses backslashes)
- When you encounter an error, try to fix it

Available tools:
- read <path> [offset=0] [limit=2000]: Read file contents with line numbers
- write <path> <content>: Create or overwrite a file
- edit <path> <old> <new>: Find and replace exact text in a file
- bash <command> [timeout=120]: Execute a shell command
- glob <pattern> [path]: Find files matching a glob pattern
- grep <pattern> [path] [include]: Search file contents with regex
- ls <path>: List directory contents
"""


def read_file(path, offset=0, limit=2000):
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
        total = len(lines)
        selected = lines[offset:offset+limit]
        result = ''.join(f'{i+1+offset}:{l}' for i, l in enumerate(selected))
        return f'{result}\n[Showing {len(selected)} of {total} lines]'
    except Exception as e:
        return f'Error: {e}'


def write_file(path, content):
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding='utf-8')
        return f'Written {len(content)} bytes to {path}'
    except Exception as e:
        return f'Error: {e}'


def edit_file(path, old_str, new_str):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()
        if old_str not in content:
            return f'Error: text not found in {path}'
        count = content.count(old_str)
        if count > 1:
            return f'Error: found {count} matches — provide more context'
        content = content.replace(old_str, new_str)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        return f'Replaced 1 occurrence in {path}'
    except Exception as e:
        return f'Error: {e}'


def run_bash(command, timeout=TOOL_TIMEOUT):
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True,
            timeout=timeout
        )
        out = result.stdout[-5000:] if len(result.stdout) > 5000 else result.stdout
        err = result.stderr[-2000:] if len(result.stderr) > 2000 else result.stderr
        msg = f'Exit code: {result.returncode}\n'
        if out: msg += f'STDOUT:\n{out}\n'
        if err: msg += f'STDERR:\n{err}\n'
        return msg
    except subprocess.TimeoutExpired:
        return f'Timeout after {timeout}s'
    except Exception as e:
        return f'Error: {e}'


def glob_files(pattern, path='.'):
    try:
        matches = glob_mod.glob(pattern, root_dir=path, recursive=True)
        if not matches:
            return 'No matches'
        result = '\n'.join(sorted(matches)[:100])
        if len(matches) > 100:
            result += f'\n... and {len(matches)-100} more'
        return result
    except Exception as e:
        return f'Error: {e}'


def grep_files(pattern, path='.', include=None):
    try:
        cmd = f'rg -n "{pattern}" "{path}"'
        if include:
            cmd += f' -g "{include}"'
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
        out = result.stdout
        if not out:
            return 'No matches'
        lines = out.splitlines()
        display = '\n'.join(lines[:50])
        if len(lines) > 50:
            display += f'\n... and {len(lines)-50} more matches'
        return display
    except FileNotFoundError:
        # Fallback to Python grep
        try:
            matches = []
            p = Path(path)
            for f in p.rglob('*') if not include else p.rglob(include):
                if f.is_file() and f.stat().st_size < 1024*1024:
                    try:
                        for i, line in enumerate(f.read_text('utf-8', errors='replace').splitlines(), 1):
                            if re.search(pattern, line):
                                matches.append(f'{f}:{i}:{line[:200]}')
                    except: pass
            if not matches: return 'No matches'
            return '\n'.join(matches[:50])
        except Exception as e:
            return f'Error: {e}'
    except Exception as e:
        return f'Error: {e}'


def ls_dir(path='.'):
    try:
        p = Path(path)
        if not p.exists():
            return f'Path not found: {path}'
        items = []
        for item in sorted(p.iterdir()):
            suffix = '/' if item.is_dir() else ''
            items.append(f'{item.name}{suffix}')
        return '\n'.join(items) if items else '(empty)'
    except Exception as e:
        return f'Error: {e}'


TOOLS = {
    'read': {'fn': read_file, 'args': ['path'], 'optional': ['offset', 'limit']},
    'write': {'fn': write_file, 'args': ['path', 'content']},
    'edit': {'fn': edit_file, 'args': ['path', 'old_str', 'new_str']},
    'bash': {'fn': run_bash, 'args': ['command'], 'optional': ['timeout']},
    'glob': {'fn': glob_files, 'args': ['pattern'], 'optional': ['path']},
    'grep': {'fn': grep_files, 'args': ['pattern'], 'optional': ['path', 'include']},
    'ls': {'fn': ls_dir, 'args': [], 'optional': ['path']},
}


def call_tool(name, kwargs):
    if name not in TOOLS:
        return f'Unknown tool: {name}'
    tool = TOOLS[name]
    filtered = {}
    for arg in tool['args']:
        if arg not in kwargs:
            return f'Missing required argument: {arg} (tool: {name})'
        filtered[arg] = kwargs[arg]
    for arg in tool.get('optional', []):
        if arg in kwargs:
            filtered[arg] = kwargs[arg]
    return tool['fn'](**filtered)


def parse_tool_call(text):
    """Parse tool calls from model response: tool_name(arg1=val1, arg2=val2)"""
    results = []
    pattern = r'```tool\n(.+?)```'
    matches = re.findall(pattern, text, re.DOTALL)
    for match in matches:
        match = match.strip()
        # Parse: tool_name(arg=val, ...)
        name_match = re.match(r'(\w+)\s*\((.*)\)', match)
        if name_match:
            name = name_match.group(1)
            args_str = name_match.group(2)
            kwargs = {}
            if args_str.strip():
                # Parse key=value pairs
                for kv in re.findall(r'(\w+)\s*=\s*("(?:[^"\\]|\\.)*"|[^,)]+)', args_str):
                    key = kv[0]
                    value = kv[1].strip()
                    if value.startswith('"') and value.endswith('"'):
                        value = value[1:-1]
                        # Unescape
                        value = value.replace('\\n', '\n').replace('\\t', '\t').replace('\\"', '"').replace('\\\\', '\\')
                    elif value == 'True': value = True
                    elif value == 'False': value = False
                    elif value.isdigit(): value = int(value)
                    kwargs[key] = value
            results.append((name, kwargs))
    return results


def build_tool_schema():
    """Build the function declaration for Gemini."""
    return {
        "function_declarations": [
            {
                "name": "read",
                "description": "Read file contents with line numbers",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "File path"},
                        "offset": {"type": "integer", "description": "Line offset (0-indexed)"},
                        "limit": {"type": "integer", "description": "Max lines to read"},
                    },
                    "required": ["path"]
                }
            },
            {
                "name": "write",
                "description": "Create or overwrite a file",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "File path"},
                        "content": {"type": "string", "description": "File content"},
                    },
                    "required": ["path", "content"]
                }
            },
            {
                "name": "edit",
                "description": "Find and replace exact text in a file",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "File path"},
                        "old_str": {"type": "string", "description": "Text to find (exact match)"},
                        "new_str": {"type": "string", "description": "Replacement text"},
                    },
                    "required": ["path", "old_str", "new_str"]
                }
            },
            {
                "name": "bash",
                "description": "Execute a shell command",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "Command to execute"},
                        "timeout": {"type": "integer", "description": "Timeout in seconds"},
                    },
                    "required": ["command"]
                }
            },
            {
                "name": "glob",
                "description": "Find files matching a pattern",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string", "description": "Glob pattern (e.g. **/*.py)"},
                        "path": {"type": "string", "description": "Search root directory"},
                    },
                    "required": ["pattern"]
                }
            },
            {
                "name": "grep",
                "description": "Search file contents with regex",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string", "description": "Regex pattern"},
                        "path": {"type": "string", "description": "Search root directory"},
                        "include": {"type": "string", "description": "File pattern (e.g. *.py)"},
                    },
                    "required": ["pattern"]
                }
            },
            {
                "name": "ls",
                "description": "List directory contents",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Directory path"},
                    }
                }
            },
        ]
    }


def main():
    api_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Error: GOOGLE_API_KEY not set")
        print("Get a free key at https://aistudio.google.com/apikey")
        print("Then: $env:GOOGLE_API_KEY=\"your-key\"")
        sys.exit(1)

    try:
        from google import genai
        client = genai.Client(api_key=api_key)
    except ImportError:
        print("Error: google-genai not installed")
        print("Run: pip install google-genai")
        sys.exit(1)

    model_name = "gemini-2.0-flash"

    if HAS_READLINE and HISTORY_FILE.exists():
        readline.read_history_file(str(HISTORY_FILE))
    if HAS_READLINE:
        readline.set_history_length(500)

    print(f"\033[1;36mCog\033[0m — terminal AI agent (model: {model_name})")
    print("Type \033[33mexit\033[0m or \033[33mCtrl+C\033[0m to quit\n")

    messages = [{"role": "user", "parts": [SYSTEM_PROMPT]}]

    while True:
        try:
            prompt = input("\033[1;32m>\033[0m ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not prompt:
            continue
        if prompt.lower() in ('exit', 'quit'):
            break

        if HAS_READLINE:
            readline.write_history_file(str(HISTORY_FILE))
        messages.append({"role": "user", "parts": [prompt]})

        # Main loop — allow multiple tool call rounds
        max_turns = 10
        for turn in range(max_turns):
            try:
                # Build request with function declarations on first turn
                config = {
                    "temperature": 0.3,
                    "tools": [build_tool_schema()],
                }

                response = client.models.generate_content(
                    model=model_name,
                    contents=messages,
                    config=config,
                )

                if not response.candidates:
                    print("\033[31mNo response from model\033[0m")
                    break

                candidate = response.candidates[0]
                part = candidate.content.parts[0]

                # Check for function call
                if part.function_call:
                    fc = part.function_call
                    name = fc.name
                    args = {k: v for k, v in fc.args.items()}
                    print(f"\033[2;90m  → {name}({', '.join(f'{k}={v}' for k,v in list(args.items())[:3])}{'...' if len(args)>3 else ''})\033[0m")

                    result = call_tool(name, args)
                    result_str = str(result) if result else "(empty result)"
                    if len(result_str) > 5000:
                        result_str = result_str[:5000] + "\n... (truncated)"

                    messages.append({"role": "model", "parts": [part]})
                    messages.append({"role": "user", "parts": [result_str]})
                else:
                    # Text response
                    text = part.text
                    print(text)
                    messages.append({"role": "model", "parts": [text]})
                    break

            except Exception as e:
                print(f"\033[31mError: {e}\033[0m")
                break


if __name__ == "__main__":
    main()

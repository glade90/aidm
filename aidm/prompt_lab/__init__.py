"""AIDM-DES-035.8.1 — Prompt lab: replay recorded model requests, base against one tweaked build, and measure both.

Purpose: Let the owner change one thing about one prompt and see what it does to time, thinking, cost and usable answers.
Usage:   python -m aidm.prompt_lab            # then open the printed http://127.0.0.1 address
         See docs/PROMPT_LAB.md.
Change Log: 2026-12-25 COSTA — AIDM-DES-035.8.1 initial harness.

Owner-operated and local. It reads trace files and calls the configured provider; it has no engine, database connection
or game state, and it changes no prompt, schema, budget or setting of the application.
"""

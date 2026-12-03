# Smallville project instructions

- Work in small, testable phases and explain significant changes and their purpose.
- Use Windows-compatible PowerShell commands and the existing Python 3.9 environment at `.venv`.
- Use mocked API responses for offline tests. Verify the project's free-tier access before live calls and obtain approval before using paid services.
- Read credentials from environment variables. Keep secret values out of source, Git, and logs.
- Preserve the original base simulations and work with fresh forks for run and migration tests. Preserve existing local modifications.
- Bind any Django development server to loopback. Ask before destructive changes or publishing to GitHub.
- Update `PROJECT_STATUS.md` with verified progress, known issues, and next steps.
- Use Gemini Developer API embeddings through the existing REST client. Get approval and verify the project's free-tier access before live requests, including migration. Test migration offline on a fresh copy.

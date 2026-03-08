# Contributing to HashMind

Thank you for your interest in contributing to HashMind!

## Getting Started

1. **Fork** the repository
2. **Clone** your fork locally
3. **Set up** the development environment:
   ```bash
   cp .env.example .env
   docker compose up -d
   ```
4. **Run tests** to verify your setup:
   ```bash
   pip install -r requirements.txt
   pytest tests/unit/ -q
   ```

## Development Workflow

1. Create a feature branch from `main`
2. Make your changes
3. Add/update tests as needed
4. Ensure all tests pass
5. Submit a Pull Request

## Code Standards

- **Python**: Follow PEP 8, use type hints
- **Tests**: Unit tests for services, integration tests for API endpoints
- **Commits**: Clear, concise commit messages describing the "why"

## What to Contribute

### Good First Issues
- Documentation improvements
- Additional unit tests
- Bug fixes with clear reproduction steps

### Feature Contributions
- New E-KYC challenge modules (see `docs/EKYC_EXTENSION.md`)
- Content moderation improvements
- Performance optimizations
- Frontend enhancements

### E-KYC Challenges
The open-source release includes a single demo challenge. You can implement additional challenges by:
1. Extending the `BaseChallenge` class in `ekyc_service.py`
2. Adding to `CHALLENGE_MODULES` list
3. See `docs/EKYC_EXTENSION.md` for the full guide

## Pull Request Guidelines

- One feature/fix per PR
- Include tests for new functionality
- Update documentation if behavior changes
- Keep PRs focused and reviewable

## Reporting Issues

- Use GitHub Issues for bug reports and feature requests
- Include reproduction steps for bugs
- Check existing issues before creating duplicates

## Security Issues

For security vulnerabilities, please see `SECURITY.md` — do not open public issues.

## License

By contributing, you agree that your contributions will be licensed under the same license as the project.

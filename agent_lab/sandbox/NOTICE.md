The Chromium sandbox profile in seccomp.json comes from [Microsoft Playwright v1.66.0](https://github.com/microsoft/playwright/blob/v1.66.0/utils/docker/seccomp_profile.json), under the [Apache License 2.0](PLAYWRIGHT-LICENSE). The runner uses the unmodified upstream rules.

The offline runner uses Acorn 8.15.0 to identify JavaScript comments before blocked API checks. Acorn is distributed under the [MIT License](ACORN-LICENSE).

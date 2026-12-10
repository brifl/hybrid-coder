# Frontier access and cost controls

[Overview](../README.md) · [Architecture](architecture.md) · [Work contract](work-contract.md)

## First version

Launch routine jobs against the configured local Qwen endpoint. Give the controller the goal, approved scope and check profile once. Local edits, tests and repairs consume zero Codex allowance. When the developer chooses frontier help, their existing signed-in Codex session in VS Code can prepare a design or read the final candidate revision and evidence. The default background frontier budget is zero. The offline pilot requires only its local fixtures.

Use **full Codex with GPT-6.2 Astra at Extra High** to build Hybrid Coder. Account for that one-time engineering effort separately from the recurring cost of running target projects. Neither the Qwen comparison nor a scripted reference fix can be credited as development of the system by a local worker.

## Later, a bounded automatic review

OpenAI documents [Sign in with ChatGPT for local personal projects](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt) and [eligible Plus plan usage](https://developers.openai.com/siwc/quickstart). This gives a local app a supported way to request eligible inference through the Responses API. Availability depends on the account, permissions and model. It does not provide the developer's existing conversations. The repository must carry the context needed for review.

For this project, the only initial background use would be one explicitly authorized assessment of a named checkpoint. The app should show the repository, task, source that may be sent, allowed review count and a cancel control. Keep manual review usable without the integration.

1. Register the app under its own identity using the [documented local client flow](https://developers.openai.com/siwc/token-sharing-open-source). Use a stable host identity. Verify the granted plan-use scope before enabling requests. Keep credentials in user-controlled secure local storage outside all job processes.
2. Obtain express consent for background use. Only the authenticated developer's activity or explicitly authorized automation can trigger it. Never let a contributor's push, comment or pull request trigger another person's subscription. The integration is specific to this application, with no shared credentials, paid access gate or general API relay. Follow the [Sign in with ChatGPT terms](https://openai.com/policies/sign-in-with-chatgpt-terms/).
3. Send only the approved review packet. Use the [documented model list and public Responses endpoint](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference). The [current preview](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) requires streaming with storage disabled. The local process manages scheduling and context. Treat an interrupted stream as an unknown result.
4. On a missing grant, unavailable model or exhausted allowance, save the checkpoint and return control. Follow [documented error handling](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery). Do not replay an uncertain review or switch credentials to work around a limit.

Never automate the ChatGPT web UI, harvest browser sessions, copy Codex credentials into workers, rotate accounts or work around rate limits. Keep the [Terms of Use](https://openai.com/policies/terms-of-use/) and the current product documentation in scope when implementing access.

## Budget

- Start with **zero unattended frontier calls**, zero paid API fallback and zero paid overage. If enabling automatic review, reserve a single request before sending it. One review can request one bounded local revision. A second review requires a new allowance.
- Bound input size, time and call count locally. These limits cannot guarantee the exact amount of plan usage. Set an [app-specific weekly limit](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites) where available and keep credit spending disabled for a subscription-only setup.
- Plan usage draws from the applicable [shared allowance](https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-usage-limits). A normal platform API key uses [separate billing](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform). Do not infer a dollar saving from a count of local tokens.
- Compare accepted changes per unit of frontier usage and per developer minute. Include planning, review, rescue work and failures. Track elapsed time separately. Record unavailable usage as unknown.

For a connected repository, [Codex GitHub review](https://learn.chatgpt.com/docs/third-party/github) is another option for serious diff findings. Silence on a PR does not establish that the requested behavior works. Avoid running two automatic reviews for the same purpose.

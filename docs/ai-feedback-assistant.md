# AI feedback assistant

## User flow

1. A team member opens a project in Team workspace.
2. In **AI feedback assistant**, they review the disclosure and select **Generate summary**.
3. After confirming the OpenAI request, they see a summary, suggested next steps, open questions and an editable draft reply.
4. They review the draft and select **Use in message** to load it into the
   project's message composer. An existing draft is replaced only after
   confirmation. **Copy draft** remains available.
5. They review the message in the composer and select **Send message** when ready.

## Figma handoff

Create a responsive component using the portal's existing panel, typography and button styles. Use vertical Auto Layout with the heading, disclosure, action and result as separate groups. Make variants for idle, generating, error and result states. In the result variant, keep the draft editable and show a copy confirmation.

Check keyboard focus order, visible focus indicators, text contrast and screen-reader announcements for loading and errors. On mobile, stack the panel in the single-column project layout.

## API and privacy

The staff-only endpoint is `POST /portal-admin/projects/{project_id}/assistant/feedback-summary`. It sends the service, status, up to 20 recent project messages and up to 10 teaser feedback entries to OpenAI. Each text is limited to 1,200 characters. Client email, account credentials, video files and download links are excluded from the constructed request. Message text may itself contain personal information, so review it before generating.

The response is structured into a summary, action items, questions and a draft reply. The app does not save or send the generated draft automatically. Configure `OPENAI_API_KEY` and `OPENAI_MODEL` on the server. A generation may incur API charges.

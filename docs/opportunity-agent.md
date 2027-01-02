# Business opportunity agent

Open Team workspace → AI opportunities. Set the service focus and search for a type of contract, location or procurement notice. The agent searches public sources and evaluates stated requirements against the focus. Each result links to its cited source. Check availability, eligibility, deadlines and budget on the original page before taking action.

The team can also paste a brief from a source it is authorized to use. Save relevant results, edit the outreach draft, record notes and move opportunities through new, reviewing, contacted, proposal, won, lost or archived. Saving a stage records the team's decision. The system does not contact companies or submit bids.

## Follow-ups

For each saved opportunity, enter a follow-up date and action, then save changes. The saved opportunities section highlights dates due today or earlier and offers filters for due, upcoming, unscheduled and closed opportunities. Dates use the viewer's local calendar. Won, lost and archived opportunities are excluded from due counts. Clear the date and save to remove a follow-up. These are in-portal reminders; email notifications and automatic outreach are not enabled.

## Configuration

Set `OPENAI_API_KEY` on the server. The existing `OPENAI_MODEL` setting controls assessment. `OPENAI_SEARCH_MODEL` controls discovery and defaults to `gpt-6.3-astra`. Select a model available to your API project that supports the Responses web search tool. Assessment requires structured output support. Search and assessment incur API usage when the team runs them. No scheduled search is enabled.

The search result summary is AI-generated and can be incomplete. Source links and citations do not verify that a contract is open. The agent uses public search results and does not access private portals or download tender documents. Avoid placing confidential information in queries or briefs without authorization.

## Research starting points

- [Québec government — finding business opportunities](https://www.quebec.ca/gouvernement/faire-affaire-gouvernement/preparer-marches-publics/occasions-affaires)
- [Publicis producer role](https://careers.publicisgroupe.com/publicisgroupeanz/jobs/179012?lang=en-US) illustrates production coordination requirements.
- [Fever Montréal content producer role](https://careers.feverup.com/jobs/5025670101/social-media-video-producer-content-creator/) illustrates social video requirements. Employment listings are examples of market needs, and may not be suitable contracts.
- [OpenAI web search documentation](https://developers.openai.com/api/docs/guides/tools-web-search)

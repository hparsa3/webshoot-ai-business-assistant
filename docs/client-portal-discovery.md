# Webshoot Inc. Client & Production Portal — Discovery Draft

## Product goal

Give Webshoot Inc. clients one secure place to check their active projects, understand the next step, and exchange project files with the production team. Give staff a small workspace for keeping project status and client-facing updates current.

## Users and permissions

### Client

- Sign in to a private account.
- See only projects associated with their account.
- Open a project to view service, current status, target date, milestones, and updates.
- View and download files shared by the Webshoot Inc. team.
- Upload files requested for their project.
- See a clear confirmation or recovery message after an action.

### Webshoot Inc. team member

- Find projects and clients.
- Create or update project status, dates, milestones, and client-facing updates.
- Upload files for a client and review files the client provided.
- See which actions are internal and which updates the client can see.

## Proposed first-release scope

1. Secure sign-in and sign-out.
2. Client dashboard with active and completed projects.
3. Project detail page with status, next milestone, target date, and a chronological update list.
4. Project file area with upload and download states.
5. Team project list and a basic project update form.
6. Responsive layouts for phone, tablet, and desktop.
7. Accessible keyboard focus, labels, contrast, and announced form feedback.

Real-time status changes are part of the product direction. The first interface should clearly show freshness and loading states; implementation can begin with a reliable refresh after an update, then add WebSocket live updates as a separate technical slice.

## Main user flows

### Client checks project progress

Sign in → dashboard → choose project → review status and next milestone → read recent update → return to dashboard.

### Client provides a requested file

Open project → Files → choose file → confirm upload → see the file in the project list or a useful retry message.

### Team updates a client

Open project → change status or milestone → write a client-facing update → save → confirm that the client can see the change.

## Figma screens to design

1. Sign-in screen, including validation and error states.
2. Client dashboard, including empty, loading, and populated states.
3. Project details, including status, timeline, files, and updates.
4. File upload interaction, including progress, success, file type/size error, and retry.
5. Team project list and project update form.
6. Mobile variants for the dashboard and project details.

## Front-end learning goals

- React with TypeScript for typed pages, reusable components, props, and API responses.
- Design tokens for color, spacing, type, radius, and status colors.
- Components for navigation, project cards, status badges, milestones, file rows, and feedback messages.
- Responsive layouts and practical accessibility checks.
- Loading, empty, error, and disconnected states as part of the design rather than afterthoughts.

## Proposed implementation order

Requirements and user flows → low-fidelity Figma wireframes → visual design system and components → clickable prototype → React/TypeScript front end with realistic sample data → API integration → real-time updates → verification and deployment.

## Decisions to confirm before detailed Figma design

- Account access: team-invited clients or public self-registration.
- File uploads in the first release: client uploads, team uploads, or both.
- Project statuses to show clients and which status changes produce a notification.
- Whether clients can comment or message the team inside each project.

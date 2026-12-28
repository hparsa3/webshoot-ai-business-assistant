const form = document.querySelector("#inquiry-form");
const serviceOptions = document.querySelectorAll('input[name="service_type"]');
const serviceHint = document.querySelector("#service-hint");
const messageInput = document.querySelector("#message");
const messageHint = document.querySelector("#message-hint");
const dateLabel = document.querySelector("#date-label");
const submitButton = document.querySelector("#submit-button");
const resultCard = document.querySelector("#result-card");
const statusMessage = document.querySelector("#status-message");
const bookingDate = form.elements.booking_date;
const bookingTime = form.elements.booking_time;
fetch("/booking-config").then(response => response.ok ? response.json() : null)
  .then(config => { if (config?.timeZone) document.querySelector("#booking-zone").textContent = `(optional · ${config.timeZone})`; })
  .catch(() => {});
function requireBookingPair() {
  bookingDate.required = Boolean(bookingTime.value);
  bookingTime.required = Boolean(bookingDate.value);
}
bookingDate.addEventListener("input", requireBookingPair);
bookingTime.addEventListener("input", requireBookingPair);

const serviceCopy = {
  photography: {
    hint: "For portraits, events, brand photography, and more.",
    prompt: "What are you looking to photograph? Include the date, location, and style if you know them.",
    date: "Event or session date",
  },
  videography: {
    hint: "For events, brand films, interviews, and video content.",
    prompt: "What would you like filmed? Tell us about the date, location, and type of video.",
    date: "Filming date",
  },
  both: {
    hint: "Choose this for combined photo and video coverage.",
    prompt: "Tell us about your event or project and what you need captured in photos and video.",
    date: "Event or project date",
  },
  website_design: {
    hint: "For new websites, redesigns, and digital experiences.",
    prompt: "What is the website for? Share any pages, features, or examples you have in mind.",
    date: "Target launch date",
  },
  music_production: {
    hint: "For composition, arrangement, recording, mixing, and mastering.",
    prompt: "Tell us about the track, genre, production help you need, and any reference songs.",
    date: "Target completion date",
  },
  music_video: {
    hint: "For concepts, filming, and music video production.",
    prompt: "Is the song ready? Describe your video concept, filming location, and intended platform.",
    date: "Target filming date",
  },
};

serviceOptions.forEach((option) => option.addEventListener("change", () => {
  const copy = serviceCopy[option.value];
  serviceHint.textContent = copy?.hint ?? "Your selection helps us ask the right questions.";
  messageInput.placeholder = copy?.prompt ?? "Share the details you have so far…";
  messageHint.textContent = copy
    ? "A few service-specific details help us prepare a useful response."
    : "A few details help us prepare a useful response.";
  dateLabel.firstChild.textContent = `${copy?.date ?? "Event or project date"} `;
}));

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  statusMessage.textContent = "";
  submitButton.disabled = true;
  submitButton.textContent = "Saving inquiry…";

  const data = new FormData(form);
  const payload = {
    client_name: data.get("client_name").trim(),
    email: data.get("email").trim(),
    service_type: data.get("service_type"),
    event_date: data.get("event_date") || null,
    booking_date: data.get("booking_date") || null,
    booking_time: data.get("booking_time") || null,
    message: data.get("message").trim(),
  };

  try {
    const response = await fetch("/inquiries", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Please check your details and try again.");

    resultCard.hidden = false;
    resultCard.scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (error) {
    statusMessage.textContent = error.message || "Could not connect to the Webshoot Inc. server.";
  } finally {
    submitButton.disabled = false;
    submitButton.innerHTML = 'Send inquiry <span aria-hidden="true">→</span>';
  }
});

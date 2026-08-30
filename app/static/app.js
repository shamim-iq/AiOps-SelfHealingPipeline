const form = document.querySelector("#weather-form");
const city = document.querySelector("#city");
const card = document.querySelector("#weather-card");
const forecast = document.querySelector("#forecast");
const place = document.querySelector("#place");
const date = document.querySelector("#date");
const locationNote = document.querySelector("#location-note");
const todayStats = document.querySelector("#today-stats");
const unitButtons = document.querySelectorAll(".unit-button");
const atmosphereButtons = document.querySelectorAll(".atmosphere-item");

let activeUnit = "f";
let activeWeather = null;
let activeForecast = [];
let activeForecastIndex = -1;

function renderMetric(label, value) {
  const display = value === null || value === undefined ? "n/a" : value;
  return `<div class="metric"><span>${label}</span><strong>${display}</strong></div>`;
}

function iconFor(condition) {
  const value = condition.toLowerCase();
  if (value.includes("storm") || value.includes("thunder")) return "⚡";
  if (value.includes("rain") || value.includes("shower")) return "☂";
  if (value.includes("cloud")) return "☁";
  if (value.includes("clear") || value.includes("sun") || value.includes("hot")) return "☀";
  if (value.includes("night") || value.includes("moon")) return "☾";
  return "≈";
}

function skyFor(condition) {
  const value = condition.toLowerCase();
  if (value.includes("storm") || value.includes("thunder")) return "stormy";
  if (value.includes("wind")) return "windy";
  if (value.includes("cloud") || value.includes("rain") || value.includes("shower")) return "cloudy";
  if (value.includes("night") || value.includes("moon")) return "night";
  return "sunny";
}

function toCelsius(value) {
  return Math.round((value - 32) * (5 / 9));
}

function formatTemp(value) {
  if (value === null || value === undefined) return "n/a";
  return activeUnit === "f" ? `${value} F` : `${toCelsius(value)} C`;
}

function formatBigTemp(value) {
  if (value === null || value === undefined) return "--";
  return activeUnit === "f" ? value : toCelsius(value);
}

function unitLabel() {
  return activeUnit.toUpperCase();
}

function setSkyMode(mode) {
  document.body.classList.remove("sky-sunny", "sky-cloudy", "sky-stormy", "sky-windy", "sky-night");
  document.body.classList.add(`sky-${mode}`);
  atmosphereButtons.forEach((button) => {
    button.classList.toggle("active", button.dataset.sky === mode);
  });
}

function renderCurrent(weather) {
  const selectedForecast = activeForecast[activeForecastIndex];
  const headline = selectedForecast ? selectedForecast.condition : weather.condition;
  const displayTemp = selectedForecast ? selectedForecast.high_f : weather.temperature_f;
  const lowTemp = selectedForecast ? selectedForecast.low_f : null;
  const summary = selectedForecast
    ? `${selectedForecast.day} trends ${headline.toLowerCase()} with a high of ${formatTemp(selectedForecast.high_f)} and a low of ${formatTemp(selectedForecast.low_f)}.`
    : `${weather.condition} now, feels like ${formatTemp(weather.feels_like_f)}, with ${weather.wind_mph ?? "n/a"} mph wind.`;

  card.innerHTML = `
    <div class="temperature-row">
      <div class="temperature">${formatBigTemp(displayTemp)}<span class="degree">${unitLabel()}</span></div>
      <div class="weather-symbol" title="${headline}" aria-hidden="true">${iconFor(headline)}</div>
    </div>
    <h1 class="condition">${headline}</h1>
    <p class="summary-line">${summary}</p>
    <div class="weather-details">
      ${renderMetric("Condition", headline)}
      ${renderMetric("Feels like", formatTemp(weather.feels_like_f))}
      ${renderMetric("Humidity", weather.humidity_percent === null ? null : `${weather.humidity_percent}%`)}
      ${renderMetric("Wind", weather.wind_mph === null ? null : `${weather.wind_mph} mph`)}
      ${lowTemp === null ? "" : renderMetric("Night low", formatTemp(lowTemp))}
    </div>
  `;
  setSkyMode(skyFor(headline));
}

function renderTodayStats(weather) {
  todayStats.innerHTML = `
    <article class="today-stat">
      <span class="today-icon" aria-hidden="true">☀</span>
      <div><span>Feels like</span><strong>${formatTemp(weather.feels_like_f)}</strong></div>
    </article>
    <article class="today-stat">
      <span class="today-icon" aria-hidden="true">≈</span>
      <div><span>Wind</span><strong>${weather.wind_mph ?? "n/a"} mph</strong></div>
    </article>
    <article class="today-stat">
      <span class="today-icon" aria-hidden="true">◌</span>
      <div><span>Humidity</span><strong>${weather.humidity_percent ?? "n/a"}%</strong></div>
    </article>
    <article class="today-stat">
      <span class="today-icon" aria-hidden="true">◐</span>
      <div><span>Visibility</span><strong>${weather.visibility_miles ?? "n/a"} mi</strong></div>
    </article>
    <article class="today-stat">
      <span class="today-icon" aria-hidden="true">↥</span>
      <div><span>Pressure</span><strong>${weather.pressure_mb ?? "n/a"} mb</strong></div>
    </article>
    <article class="today-stat">
      <span class="today-icon" aria-hidden="true">☾</span>
      <div><span>Sunset</span><strong>${weather.sunset}</strong></div>
    </article>
  `;
}

function renderForecast(days) {
  if (!days.length) {
    forecast.innerHTML = '<span class="muted">Forecast data unavailable.</span>';
    return;
  }

  forecast.innerHTML = days
    .map(
      (day, index) => `
        <button class="forecast-card ${index === activeForecastIndex ? "active" : ""}" type="button" data-index="${index}">
          <div class="forecast-day">${day.day}</div>
          <div class="forecast-icon">${iconFor(day.condition)}</div>
          <div class="forecast-condition">${day.condition}</div>
          <div class="forecast-temp">${formatTemp(day.high_f)} / ${formatTemp(day.low_f)}</div>
        </button>
      `,
    )
    .join("");

  forecast.querySelectorAll(".forecast-card").forEach((button) => {
    button.addEventListener("click", () => {
      activeForecastIndex = Number(button.dataset.index);
      renderCurrent(activeWeather);
      renderForecast(activeForecast);
    });
  });
}

async function loadWeather(selectedCity) {
  card.innerHTML = '<span class="muted">Loading weather...</span>';
  forecast.innerHTML = "";

  try {
    const response = await fetch(`/api/weather?city=${encodeURIComponent(selectedCity)}`);
    if (!response.ok) {
      throw new Error(`Weather request failed with ${response.status}`);
    }

    const payload = await response.json();
    const weather = payload.weather;
    activeWeather = weather;
    activeForecast = payload.forecast ?? [];
    activeForecastIndex = -1;
    place.textContent = `${weather.city}, ${weather.region}`;
    locationNote.textContent = `${weather.city}, ${weather.region}`;
    renderCurrent(weather);
    renderTodayStats(weather);
    renderForecast(activeForecast);
  } catch (error) {
    card.innerHTML = `<span class="error">${error.message}</span>`;
    forecast.innerHTML = "";
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  loadWeather(city.value);
});

unitButtons.forEach((button) => {
  button.addEventListener("click", () => {
    activeUnit = button.dataset.unit;
    unitButtons.forEach((unitButton) => {
      unitButton.classList.toggle("active", unitButton === button);
    });
    if (activeWeather) {
      renderCurrent(activeWeather);
      renderTodayStats(activeWeather);
      renderForecast(activeForecast);
    }
  });
});

atmosphereButtons.forEach((button) => {
  button.addEventListener("click", () => {
    setSkyMode(button.dataset.sky);
  });
});

date.textContent = new Intl.DateTimeFormat("en", {
  weekday: "long",
  month: "long",
  day: "numeric",
}).format(new Date());

loadWeather(city.value);

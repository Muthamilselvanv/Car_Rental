const qs = (selector, root = document) => root.querySelector(selector);
const page = document.body.dataset.page;
const filtersInUrl = new URLSearchParams(location.search);
const money = (amount) => new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", maximumFractionDigits: 2,
}).format(amount);
const esc = (value = "") => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const getData = (form) => Object.fromEntries(new FormData(form));
const json = (method, data) => ({method, body: JSON.stringify(data)});
const safeImage = (url) => /^\/(assets|fleet)\/[\w./-]+$/.test(url) ? url : "/assets/hero.webp";
const dateLocal = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

async function api(path, options = {}) {
  const response = await fetch("/api/v1" + path, {
    ...options,
    headers: {"X-Rental-Request": "1", ...(options.body ? {"Content-Type": "application/json"} : {})},
  });
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.error?.fields?.map((error) => [error.field, error.message].filter(Boolean).join(": ")).join(". ");
    const error = new Error(detail || data.error?.message || "The request could not be completed.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function notice(container, message) {
  container.innerHTML = '<p class="notice" role="status"></p>';
  container.firstElementChild.textContent = message;
}

function feedback(form, message, success = false) {
  let element = qs(".feedback", form);
  if (!element) {
    element = document.createElement("p");
    element.className = "feedback";
    element.setAttribute("role", "status");
    form.append(element);
  }
  element.textContent = message;
  element.classList.toggle("ok", success);
  element.hidden = !message;
}

function submit(form, action) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.submitter ?? qs("button", form);
    const label = button.textContent;
    button.disabled = true;
    button.textContent = "Please wait…";
    feedback(form, "");
    try {
      await action(getData(form), form);
    } catch (error) {
      feedback(form, error.message);
    } finally {
      button.disabled = false;
      button.textContent = label;
    }
  });
}

function dateFields(container) {
  for (const input of container.querySelectorAll('input[type="date"]')) {
    input.min = dateLocal();
    if (filtersInUrl.has(input.name)) input.value = filtersInUrl.get(input.name);
  }
}

const account = api("/me").catch(() => null);
account.then((user) => {
  if (!user) return;
  qs("#account").innerHTML = `<a href="/bookings">My bookings</a>
    ${user.role === "admin" ? '<a href="/admin">Admin</a>' : ""}
    <button id="sign-out" class="button outline small">Sign out</button>`;
  qs("#sign-out").onclick = async () => {
    await api("/auth/logout", {method: "POST"});
    location.assign("/");
  };
});

function carCards(vehicles, params) {
  const dates = new URLSearchParams();
  for (const field of ["pickup_date", "return_date"]) if (params.has(field)) dates.set(field, params.get(field));
  const query = dates.size ? "?" + dates : "";
  return vehicles.map((car) => `<article class="card">
    <a href="/cars/${car.id}${query}" aria-label="View ${esc(car.name)}">
      <img src="${safeImage(car.image)}" alt="${esc(car.name)}" loading="lazy">
    </a>
    <div class="card-body"><small>${esc(car.location)}</small><h3>${esc(car.name)}</h3>
      <div class="card-meta"><span>${esc(car.transmission)}</span><span>·</span><span>${esc(car.fuel)}</span><span>·</span><span>${car.seats} seats</span></div>
      <div class="card-foot"><span><strong>${money(car.rate)}</strong> <small>/ day</small></span>
        <a class="button outline small" href="/cars/${car.id}${query}">View car <span aria-hidden="true">→</span></a></div>
    </div></article>`).join("");
}

async function catalog() {
  const grid = qs("#vehicles");
  const form = qs("#filters");
  let generation = 0;

  async function load(params) {
    const turn = ++generation;
    notice(grid, "Loading vehicles…");
    if (form) {
      qs("#results").textContent = "";
      qs("#pagination").replaceChildren();
    }
    try {
      const response = await api("/cars?" + params);
      if (generation !== turn) return;
      if (response.items.length) grid.innerHTML = carCards(response.items, params);
      else notice(grid, "No cars match your search. Try another location or different dates.");
      if (form) {
        qs("#results").textContent = `${response.total} ${response.total === 1 ? "car" : "cars"} found`;
        const pager = qs("#pagination");
        pager.replaceChildren();
        for (const [label, next] of [["Previous", response.page - 1], ["Next", response.page + 1]]) {
          if (next < 1 || next > Math.ceil(response.total / response.limit)) continue;
          const button = Object.assign(document.createElement("button"), {className: "button outline", textContent: label});
          button.onclick = () => {
            const updated = new URLSearchParams(params);
            updated.set("page", next);
            history.replaceState(null, "", "/cars?" + updated);
            load(updated);
          };
          pager.append(button);
        }
      }
    } catch (error) {
      if (generation === turn) notice(grid, error.message);
    }
  }

  if (!form) {
    dateFields(qs("#home-search"));
    await load(new URLSearchParams({limit: "3"}));
    return;
  }
  const categories = await api("/categories").catch(() => []);
  for (const category of categories) form.elements.category.add(new Option(category.name, category.id));
  for (const [name, value] of filtersInUrl) if (form.elements.namedItem(name)) form.elements[name].value = value;
  dateFields(form);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const params = new URLSearchParams(Object.entries(getData(form)).filter(([, value]) => value !== ""));
    history.replaceState(null, "", "/cars?" + params);
    load(params);
  });
  await load(new URLSearchParams([...filtersInUrl].filter(([, value]) => value !== "")));
}

function authentication() {
  const form = qs("#auth-form");
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  if (page === "reset-password" && token) history.replaceState(null, "", location.pathname);
  submit(form, async (data) => {
    if (page === "forgot-password") {
      const response = await api("/auth/reset-request", json("POST", data));
      feedback(form, response.message, true);
      return;
    }
    if (page === "reset-password") {
      if (!token) throw new Error("Open the reset link from your email.");
      await api("/auth/reset-confirm", json("POST", {...data, token}));
      location.assign("/login");
      return;
    }
    const user = await api("/auth/" + page, json("POST", data));
    const next = filtersInUrl.get("next");
    const safeNext = next && /^\/cars\/\d+(?:\?|$)/.test(next);
    location.assign(safeNext ? next : user.role === "admin" ? "/admin" : "/bookings");
  });
}

async function detail() {
  const target = qs("#detail");
  const car = await api("/cars/" + location.pathname.split("/").pop());
  const user = await account;
  target.innerHTML = `<div class="detail-layout"><div>
    <img src="${safeImage(car.image)}" alt="${esc(car.name)}">
    <h1>${esc(car.name)}.</h1><div class="detail-meta">${esc(car.location)} · ${esc(car.transmission)} · ${esc(car.fuel)} · ${car.seats} seats</div>
    <p>${esc(car.description)}</p></div>
    <aside class="panel"><h2>Choose your dates.</h2><p><strong>${money(car.rate)}</strong> / day</p>
    <form class="stack" id="quote"><label>Pickup date<input name="pickup_date" type="date" required></label>
      <label>Return date<input name="return_date" type="date" required></label>
      <button class="button outline">Check availability</button><p class="feedback" role="status" hidden></p>
    </form><div id="reserve"></div></aside></div>`;
  const form = qs("#quote", target);
  const bookBox = qs("#reserve");
  dateFields(form);
  form.addEventListener("input", () => {
    bookBox.replaceChildren();
    feedback(form, "");
  });
  submit(form, async (dates) => {
    bookBox.replaceChildren();
    const estimate = await api(`/cars/${car.id}/quote`, json("POST", dates));
    if (Object.entries(dates).some(([name, date]) => form.elements[name].value !== date)) return;
    feedback(form, estimate.available
      ? `Available · ${estimate.days} day(s) · ${money(estimate.total)} total`
      : "This vehicle is unavailable for these dates.", estimate.available);
    if (!estimate.available) return;
    if (!user) {
      const next = location.pathname + "?" + new URLSearchParams(dates);
      bookBox.innerHTML = `<a class="button primary" href="/login?${new URLSearchParams({next})}">Sign in to book</a>`;
      return;
    }
    bookBox.innerHTML = '<button type="button" class="button primary">Request booking →</button>';
    const button = qs("button", bookBox);
    button.onclick = async () => {
      button.disabled = true;
      try {
        const booking = await api("/bookings", json("POST", {...dates, car_id: car.id}));
        location.assign("/bookings?booked=" + booking.id);
      } catch (error) {
        feedback(form, error.message);
        button.disabled = false;
      }
    };
  });
}

function bookingRow(row, action = "") {
  return `<div class="row-item"><div><strong>${esc(row.car_name)} · #${row.id}</strong>
    <p>${esc(row.pickup_date)} → ${esc(row.return_date)} · ${money(row.total)} · ${esc(row.status)}</p>
    </div><div class="aux-actions">${action}</div></div>`;
}

function paging(container, pageIndex, count, load) {
  const controls = document.createElement("div");
  controls.className = "pagination";
  for (const [label, delta] of [["Previous", -1], ["Next", 1]]) {
    if ((delta < 0 && pageIndex === 1) || (delta > 0 && count < 25)) continue;
    const button = Object.assign(document.createElement("button"), {className: "button outline small", textContent: label});
    button.onclick = () => load(pageIndex + delta);
    controls.append(button);
  }
  container.append(controls);
}

async function bookings() {
  const container = qs("#bookings");
  const user = await account;
  if (!user) {
    container.innerHTML = '<p class="notice"><a class="text-link" href="/login">Sign in</a> to view your bookings.</p>';
    return;
  }
  async function load(index = 1) {
    try {
      const rows = await api("/bookings?page=" + index);
      container.innerHTML = `<div class="panel">${rows.length ? rows.map((row) => {
        const canCancel = ["pending", "confirmed"].includes(row.status) && row.pickup_date > dateLocal();
        const cancel = canCancel ? `<button class="button outline small" data-cancel="${row.id}">Cancel booking</button>` : "";
        const payment = row.status === "confirmed" ? `<button class="button outline small" data-payment="${row.id}">Payment instructions</button>` : "";
        const action = cancel + payment;
        return bookingRow(row, action);
      }).join("") : "<p>No bookings on this page.</p>"}<p class="feedback" role="status" hidden></p></div>`;
      if (filtersInUrl.has("booked") && rows.some((row) => String(row.id) === filtersInUrl.get("booked"))) {
        const success = document.createElement("p");
        success.className = "notice";
        success.textContent = "Booking requested. You can track its status here.";
        container.prepend(success);
      }
      paging(container, index, rows.length, load);
      for (const button of container.querySelectorAll("[data-payment]")) {
        button.onclick = async () => {
          button.disabled = true;
          try {
            const result = await api(`/bookings/${button.dataset.payment}/payment`);
            if (result.upi_url?.startsWith("upi://pay?")) {
              const link = document.createElement("a");
              link.href = result.upi_url;
              link.className = "button outline small";
              link.textContent = "Open UPI app";
              button.replaceWith(link);
              feedback(container, "Payments are reconciled manually by support.", true);
            } else {
              feedback(container, "Contact support for payment instructions.", true);
            }
          } catch (error) {
            feedback(container, error.message);
          } finally {
            button.disabled = false;
          }
        };
      }
      for (const button of container.querySelectorAll("[data-cancel]")) {
        button.onclick = async () => {
          if (!window.confirm("Cancel this booking?")) return;
          button.disabled = true;
          try {
            await api(`/bookings/${button.dataset.cancel}/cancel`, {method: "POST"});
            await load(index);
          } catch (error) {
            feedback(container, error.message);
            button.disabled = false;
          }
        };
      }
    } catch (error) {
      notice(container, error.message);
    }
  }
  const profile = qs("#profile");
  profile.innerHTML = `<form class="panel stack"><h2>My profile</h2><label>Name<input name="name" required minlength="2" maxlength="100" value="${esc(user.name)}"></label>
    <label>Phone<input name="phone" type="tel" value="${esc(user.phone)}"></label><button class="button dark">Save profile</button></form>`;
  const form = qs("form", profile);
  submit(form, async (data) => {
    await api("/me", json("PATCH", data));
    feedback(form, "Profile updated.", true);
  });
  await load();
}

const adminLabel = {"cars":"Fleet","categories":"Categories","bookings":"Bookings","customers":"Customers","inquiries":"Inquiries"};

async function admin() {
  const container = qs("#admin");
  const user = await account;
  if (user?.role !== "admin") {
    notice(container, user ? "Administrator access required." : "Sign in with an administrator account.");
    return;
  }
  const stats = await api("/admin/dashboard");
  container.className = "dashboard";
  container.innerHTML = `<div class="stats">
   <div>Cars<strong>${stats.cars}</strong></div><div>Customers<strong>${stats.customers}</strong></div>
   <div>Bookings<strong>${stats.bookings}</strong></div><div>Completed rental value<strong>${money(stats.completed_booking_value)}</strong></div></div>
   <section class="panel"><label>Manage <select id="admin-nav">${Object.entries(adminLabel).map(([key, name]) => `<option value="${key}">${name}</option>`).join("")}</select></label>
   <div id="admin-list"></div><div id="admin-form"></div></section>`;
  const list = qs("#admin-list");
  const editor = qs("#admin-form");
  const nav = qs("#admin-nav");
  let generation = 0;
  async function load(index = 1) {
    const turn = ++generation;
    const group = nav.value;
    editor.replaceChildren();
    notice(list, "Loading…");
    try {
      const rows = await api(group === "categories" ? "/categories" : `/admin/${group}?page=${index}`);
      if (generation !== turn) return;
      list.innerHTML = rows.map((row) => {
        if (group === "bookings") {
          const choices = {pending: ["confirmed", "cancelled"], confirmed: ["completed", "cancelled"]};
          return bookingRow(row, (choices[row.status] || []).map((state) =>
            `<button class="button outline small" data-id="${row.id}" data-state="${state}">Mark ${state}</button>`).join(""));
        }
        if (group === "customers") return `<div class="row-item"><span>${esc(row.name)} · ${esc(row.email)}</span><button class="button outline small" data-id="${row.id}" data-state="${!row.active}">${row.active ? "Deactivate" : "Activate"}</button></div>`;
        if (group === "inquiries") return `<div class="row-item"><div><strong>${esc(row.name)} · ${esc(row.email)}</strong><p>${esc(row.message)}</p></div></div>`;
        return `<div class="row-item"><span>${esc(row.name)}${group === "cars" ? ` · ${esc(row.location)} · ${money(row.rate)} · ${row.active ? "Active" : "Hidden"}` : ""}</span><button class="button outline small" data-id="${row.id}">Edit</button></div>`;
      }).join("") || '<p class="notice">No records on this page.</p>';
      if (group !== "categories") paging(list, index, rows.length, load);
      if (["cars", "categories"].includes(group)) {
        const add = Object.assign(document.createElement("button"), {textContent: group === "cars" ? "Add vehicle" : "Add category", className: "button dark small"});
        add.onclick = () => openEditor(group, {}, index);
        list.append(add);
      }
      for (const button of list.querySelectorAll("[data-id]")) {
        button.onclick = async () => {
          try {
            const row = rows.find((item) => item.id === Number(button.dataset.id));
            if (group === "cars" || group === "categories") {
              await openEditor(group, row, index);
              return;
            }
            button.disabled = true;
            const data = group === "customers" ? {active: button.dataset.state === "true"} : {status: button.dataset.state};
            await api(`/admin/${group}/${row.id}`, json("PATCH", data));
            await load(index);
          } catch (error) {
            feedback(list, error.message);
            button.disabled = false;
          }
        };
      }
    } catch (error) {
      if (generation === turn) notice(list, error.message);
    }
  }
  async function openEditor(group, row, index) {
    const categories = group === "cars" ? await api("/categories") : [];
    const input = (name, label, type = "text", attributes = "") =>
      `<label>${label}<input name="${name}" type="${type}" value="${esc(row[name])}" ${attributes}></label>`;
    const select = (name, label, entries) => `<label>${label}<select name="${name}" required>${entries.map(([value, text]) =>
      `<option value="${esc(value)}" ${String(row[name]) === String(value) ? "selected" : ""}>${esc(text)}</option>`).join("")}</select></label>`;
    editor.innerHTML = `<form class="stack"><h2>${row.id ? "Edit" : "Add"} ${group === "cars" ? "vehicle" : "category"}</h2>
      ${input("name","Name","text","required minlength=2")}
      ${group === "cars" ? [
        select("category_id","Category",categories.map((item) => [item.id,item.name])),
        input("location","Location","text","required"),
        select("transmission","Transmission",["Automatic","Manual"].map((v) => [v,v])),
        select("fuel","Fuel",["Petrol","Diesel","Hybrid","Electric"].map((v) => [v,v])),
        input("seats","Seats","number","required min=1 max=20"),
        input("rate","Daily rate (₹)","number","required min=0 step=0.01"),
        input("image","Image path, e.g. /assets/audi.webp","text","required"),
        input("description","Description"),
        select("active","Visibility",[["true","Active"],["false","Hidden"]]),
      ].join("") : ""}
      <button class="button primary">Save</button></form>`;
    const form = qs("form", editor);
    qs("input", form).focus();
    submit(form, async (values) => {
      if (group === "cars") {
        values.active = values.active === "true";
        values.seats = Number(values.seats);
        values.category_id = Number(values.category_id);
      }
      await api(`/admin/${group}${row.id ? "/" + row.id : ""}`, json(row.id ? "PUT" : "POST", values));
      await load(index);
    });
  }
  nav.onchange = () => load();
  await load();
}

async function start() {
  if (["home", "cars"].includes(page)) await catalog();
  if (["login", "register", "forgot-password", "reset-password"].includes(page)) authentication();
  if (page === "detail") await detail();
  if (page === "bookings") await bookings();
  if (page === "admin") await admin();
  if (page === "contact") {
    const form = qs("#contact-form");
    submit(form, async (data) => {
      const result = await api("/contact", json("POST", data));
      form.reset();
      feedback(form, result.message, true);
    });
  }
}

start().catch((error) => notice(qs("#detail") || qs("#admin") || qs("main"), error.message));

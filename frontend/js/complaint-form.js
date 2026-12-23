/* Shared helpers for the complaint registration pages (text, voice, image). */
(function () {
  "use strict";

  const HYDERABAD = [17.385, 78.4867];

  const Form = {
    /* Adds an interactive Leaflet map: click to set coordinates, or use the device location. */
    initLocationPicker({ mapId, latInput, lonInput, addressInput, statusEl, useLocationBtn }) {
      const map = L.map(mapId).setView(HYDERABAD, 12);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        referrerPolicy: "strict-origin-when-cross-origin",
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(map);
      let marker = null;

      function place(lat, lon, pan = true) {
        latInput.value = lat.toFixed(6);
        lonInput.value = lon.toFixed(6);
        if (marker) marker.setLatLng([lat, lon]);
        else marker = L.marker([lat, lon]).addTo(map);
        if (pan) map.setView([lat, lon], Math.max(map.getZoom(), 15));
        statusEl.textContent = `Pinned at ${lat.toFixed(5)}, ${lon.toFixed(5)}`;
      }

      map.on("click", (e) => place(e.latlng.lat, e.latlng.lng, false));

      useLocationBtn.addEventListener("click", () => {
        if (!navigator.geolocation) {
          CIS.toast("Location is not supported by this browser. Pick the point on the map instead.", "warning");
          return;
        }
        statusEl.textContent = "Requesting permission to read your location...";
        navigator.geolocation.getCurrentPosition(
          (pos) => place(pos.coords.latitude, pos.coords.longitude),
          () => {
            statusEl.textContent = "Location permission was not granted. You can click the map or type an address.";
            CIS.toast("Location permission was not granted.", "warning");
          },
          { enableHighAccuracy: true, timeout: 10000 }
        );
      });

      return {
        map,
        setPoint: place,
        clear() {
          latInput.value = "";
          lonInput.value = "";
          if (marker) { map.removeLayer(marker); marker = null; }
          statusEl.textContent = "No point selected. The address will be converted to coordinates on submit.";
        },
      };
    },

    /* Builds a payload matching the ComplaintCreate schema. Empty optional fields become null. */
    buildPayload({ description, contactName, contactPhone, incidentDatetime, address, latitude, longitude, source, extraInfo }) {
      const toNum = (v) => (v === "" || v === null || v === undefined ? null : Number(v));
      return {
        description: description.trim(),
        contact_name: contactName ? contactName.trim() : null,
        contact_phone: contactPhone ? contactPhone.trim() : null,
        incident_datetime: incidentDatetime ? new Date(incidentDatetime).toISOString() : null,
        address: address ? address.trim() : null,
        latitude: toNum(latitude),
        longitude: toNum(longitude),
        source: source || "text",
        extra_info: extraInfo ? extraInfo.trim() : null,
      };
    },

    /* Validates the shared required fields and shows inline errors. Returns true when valid. */
    validateCore({ description, incidentDatetime, descriptionEl, datetimeEl }) {
      let ok = true;
      CIS.setFieldError(descriptionEl, "");
      if (datetimeEl) CIS.setFieldError(datetimeEl, "");
      if (description.trim().length < 10) {
        CIS.setFieldError(descriptionEl, "Describe the incident in at least 10 characters");
        ok = false;
      }
      if (incidentDatetime && new Date(incidentDatetime) > new Date()) {
        if (datetimeEl) CIS.setFieldError(datetimeEl, "The incident date cannot be in the future");
        ok = false;
      }
      return ok;
    },

    async submit(payload) {
      return CIS.api("/api/complaints", { method: "POST", body: payload });
    },

    /* Reads a JPG/PNG file and returns a preview data URL, after client-side checks. */
    previewImage(file, imgEl) {
      const allowed = ["image/jpeg", "image/png"];
      if (!allowed.includes(file.type)) {
        CIS.toast("Only JPG, JPEG and PNG images are allowed.", "error");
        return false;
      }
      if (file.size > 10 * 1024 * 1024) {
        CIS.toast("The image must be 10 MB or smaller.", "error");
        return false;
      }
      const reader = new FileReader();
      reader.onload = () => { imgEl.src = reader.result; imgEl.classList.remove("hidden"); };
      reader.readAsDataURL(file);
      return true;
    },
  };

  window.CISForm = Form;
})();

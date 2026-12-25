(() => {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const canObserve = "IntersectionObserver" in window;

  if (reducedMotion || !canObserve) {
    return;
  }

  const elements = document.querySelectorAll(
    ".hero-copy, .hero-art, .post-card, .person-card, .notification-row, .conversation-row, .chat-message, .empty-state, .sidebar-card"
  );

  if (!elements.length) {
    return;
  }

  document.documentElement.classList.add("motion-ready");

  const observer = new IntersectionObserver(
    (entries, currentObserver) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          currentObserver.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.12, rootMargin: "0px 0px -24px 0px" }
  );

  elements.forEach((element, index) => {
    element.classList.add("motion-reveal");
    element.style.setProperty("--reveal-delay", `${(index % 5) * 45}ms`);
    observer.observe(element);
  });
})();

(() => {
  const navigation = document.querySelector("[data-notification-counts-url]");
  if (!navigation) {
    return;
  }

  const updateCounts = async () => {
    if (document.hidden) {
      return;
    }

    try {
      const response = await fetch(navigation.dataset.notificationCountsUrl, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) {
        throw new Error(`Notification count request failed: ${response.status}`);
      }

      const counts = await response.json();
      [["messages", counts.unread_direct_messages], ["notifications", counts.unread_follow_notifications]].forEach(
        ([name, count]) => {
          const badge = navigation.querySelector(`[data-count-badge="${name}"]`);
          if (!badge) {
            return;
          }
          badge.textContent = count;
          badge.hidden = count === 0;
          badge.setAttribute("aria-label", `${count} unread ${name}`);
        }
      );
    } catch (error) {
      console.error("Could not refresh notification counts.", error);
    }
  };

  window.setInterval(updateCounts, 30000);
})();

(() => {
  const pickers = document.querySelectorAll("[data-emoji-picker]");

  const closePicker = (picker, restoreFocus) => {
    const trigger = picker.querySelector("[data-emoji-trigger]");
    const menu = picker.querySelector(".emoji-menu");
    menu.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) {
      trigger.focus();
    }
  };

  pickers.forEach((picker) => {
    const trigger = picker.querySelector("[data-emoji-trigger]");
    const menu = picker.querySelector(".emoji-menu");
    const target = document.querySelector(picker.dataset.emojiTarget);

    if (!target) {
      return;
    }

    trigger.addEventListener("click", () => {
      const shouldOpen = menu.hidden;
      pickers.forEach((otherPicker) => closePicker(otherPicker, false));
      menu.hidden = !shouldOpen;
      trigger.setAttribute("aria-expanded", String(shouldOpen));
    });

    picker.querySelectorAll("[data-emoji]").forEach((button) => {
      button.addEventListener("click", () => {
        const start = target.selectionStart ?? target.value.length;
        const end = target.selectionEnd ?? start;
        target.setRangeText(button.dataset.emoji, start, end, "end");
        target.dispatchEvent(new Event("input", { bubbles: true }));
        target.focus();
      });
    });

    picker.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !menu.hidden) {
        closePicker(picker, true);
      }
    });
  });

  document.addEventListener("click", (event) => {
    if (!event.target.closest("[data-emoji-picker]")) {
      pickers.forEach((picker) => closePicker(picker, false));
    }
  });
})();

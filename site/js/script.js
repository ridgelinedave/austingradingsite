/* ============================================================
   AGLM script.js  (vanilla, dependency-free)
   1. Sticky-nav shadow   2. Mobile nav toggle
   3. Smooth scroll       4. IntersectionObserver fade-ins
   5. Web3Forms submit + success state (no reload)
   6. Footer year         7. GA4 conversion events
   ============================================================ */
(function () {
  'use strict';

  /* ---- GA4 helper: guarded so a blocked/absent tag can never throw ---- */
  // gtag lives in the inline <head> snippet (CSP-hashed). Events go through this
  // same-origin file, covered by script-src 'self' -> no CSP change, no new hash.
  function gaEvent(name, params) {
    if (typeof window.gtag === 'function') { window.gtag('event', name, params || {}); }
  }
  // page slug for event context: '/', '/index.html' -> 'home'; else the filename sans .html
  var pageSlug = (function () {
    var p = (location.pathname || '').split('/').pop().replace(/\.html$/, '');
    return (!p || p === 'index') ? 'home' : p;
  })();

  /* ---- 1. Sticky-nav .scrolled shadow ---- */
  var nav = document.querySelector('.nav');
  if (nav) {
    var onScroll = function () {
      nav.classList.toggle('scrolled', window.scrollY > 20);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }

  /* ---- 2. Mobile nav toggle ---- */
  var toggle = document.querySelector('.nav-toggle');
  var links = document.querySelector('.nav-links');
  if (toggle && links) {
    var closeNav = function () {
      links.classList.remove('open');
      toggle.classList.remove('open');
      toggle.setAttribute('aria-expanded', 'false');
    };
    toggle.addEventListener('click', function () {
      var open = links.classList.toggle('open');
      toggle.classList.toggle('open', open);
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    // close drawer after tapping a link
    links.addEventListener('click', function (e) {
      if (e.target.closest('a')) closeNav();
    });
    // close on Escape
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && links.classList.contains('open')) {
        closeNav();
        toggle.focus();
      }
    });
    // close when resizing up to the desktop layout so state never gets stuck open
    var mq = window.matchMedia('(min-width:861px)');
    var onMQ = function (e) { if (e.matches) closeNav(); };
    if (mq.addEventListener) { mq.addEventListener('change', onMQ); }
    else if (mq.addListener) { mq.addListener(onMQ); }
  }

  /* ---- 3. Smooth scroll for in-page anchors ---- */
  var scrollMode = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
  document.querySelectorAll('a[href^="#"]').forEach(function (a) {
    a.addEventListener('click', function (e) {
      var id = a.getAttribute('href');
      if (id.length < 2) return;
      var target = document.querySelector(id);
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ behavior: scrollMode, block: 'start' });
      // move keyboard focus too, so the next Tab lands inside the target
      if (target.hasAttribute('tabindex')) target.focus({ preventScroll: true });
      history.replaceState(null, '', id);
    });
  });

  /* ---- 4. IntersectionObserver fade-ins ---- */
  var reveals = document.querySelectorAll('.reveal');
  if ('IntersectionObserver' in window && reveals.length) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('visible');
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
    reveals.forEach(function (el) { io.observe(el); });
  } else {
    reveals.forEach(function (el) { el.classList.add('visible'); });
  }

  /* ---- 5. Estimate form: Web3Forms submit, success state w/o reload ---- */
  // Success shows, and the lead is counted, only when Web3Forms answers success:true.
  var form = document.querySelector('.estimate-form');
  if (form) {
    var COMMERCIAL = 'Commercial or public project';
    var SEND_TIMEOUT_MS = 20000;
    var success = document.querySelector('.form-success');
    var errBox = form.querySelector('.form-error');
    var button = form.querySelector('button[type="submit"]');
    var buttonText = button.textContent;
    var jobType = form.elements.type_of_work;
    var companyField = form.querySelector('.company-field');
    var sending = false;

    var syncCompany = function () {
      companyField.classList.toggle('show', jobType.value === COMMERCIAL);
    };
    jobType.addEventListener('change', syncCompany);
    window.addEventListener('pageshow', syncCompany);
    syncCompany();

    var showError = function () {
      sending = false;
      button.disabled = false;
      button.textContent = buttonText;
      errBox.classList.add('show');
      button.focus({ preventScroll: true });
    };

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      if (sending) return;
      errBox.classList.remove('show');

      var data = new FormData(form);
      // Honeypots: nothing is sent, so never claim success. A real person whose
      // browser filled the hidden field still gets the phone number.
      if ((data.get('bot-field') || '').toString().trim() || data.get('botcheck')) {
        showError();
        return;
      }

      // Leave out blank optional fields, and company unless the job is commercial.
      var payload = {};
      data.forEach(function (v, k) {
        if (k === 'bot-field' || k === 'redirect' || !String(v).trim()) return;
        if (k === 'company' && jobType.value !== COMMERCIAL) return;
        payload[k] = v;
      });

      sending = true;
      button.disabled = true;
      button.textContent = 'Sending...';

      var aborter = 'AbortController' in window ? new AbortController() : null;
      var timer = aborter && setTimeout(function () { aborter.abort(); }, SEND_TIMEOUT_MS);

      fetch('https://api.web3forms.com/submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify(payload),
        signal: aborter ? aborter.signal : undefined
      })
        .then(function (res) {
          return res.json().then(function (body) {
            if (!res.ok || !body || body.success !== true) throw new Error('Not confirmed');
          });
        })
        .then(function () {
          clearTimeout(timer);
          form.style.display = 'none';
          success.classList.add('show');
          success.scrollIntoView({ behavior: scrollMode, block: 'center' });
          success.focus({ preventScroll: true });
          // Page and job type only. Never send contact details or message text to GA4.
          gaEvent('generate_lead', { page: payload.page, job_type: payload.type_of_work });
        }, function () {
          clearTimeout(timer);
          showError();
        });
    });
  }

  /* ---- 6. Footer year ---- */
  var yr = document.querySelector('[data-year]');
  if (yr) yr.textContent = new Date().getFullYear();

  /* ---- 7. GA4 conversion events ---- */
  // One delegated listener catches every tel:/mailto: link (static or injected).
  // We never preventDefault — the link must still dial/open mail.
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href^="tel:"], a[href^="mailto:"]');
    if (!a) return;
    var href = a.getAttribute('href') || '';
    if (href.indexOf('tel:') === 0) {
      gaEvent('phone_click', { location: pageSlug });
    } else if (href.indexOf('mailto:') === 0) {
      gaEvent('email_click', { location: pageSlug });
    }
  });
  // /thank-you never counts a lead: anyone can open or refresh that page.
})();

// ClipMint home page: smooth wheel scrolling, scroll reveals, the hero's
// rotating word and slider, the editor tabs, marquees and the floating bar.
// Everything here is decoration: with the script off the page still reads top
// to bottom and every link works.
(() => {
  const root = document.documentElement;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

  /* ---- GSAP drives the scroll motion ---- */
  // Its files are served from this site (gsap/), so nothing loads from elsewhere.
  // If they are missing, the page scrolls natively and the steps stay a grid.
  // The motion follows the reader's own scrolling, so it runs with reduced
  // motion too; only the glide to in-page links is dropped there.
  const motion = window.gsap && window.ScrollTrigger && window.ScrollSmoother && window.SplitText;
  if (motion) gsap.registerPlugin(ScrollTrigger, ScrollSmoother, SplitText);

  /* ---- nav turns solid, floating bar shows between hero and download ---- */
  const nav = $(".nav"), dock = $(".dock"), hero = $(".hero"), dl = $("#download"), finalCta = $(".final");
  const onScroll = () => {
    nav.classList.toggle("solid", scrollY > 8);
    const past = hero.getBoundingClientRect().bottom < 0;
    const near = [dl, finalCta].some((el) => { const r = el.getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0; });
    dock.classList.toggle("show", past && !near);
    // Leaves at the closing panel, so its buttons and the footer stay sharp.
    edge.classList.toggle("show", scrollY > 60 && finalCta.getBoundingClientRect().top > innerHeight * 0.75);
  };
  // The page melts into a progressive blur at the bottom edge of the screen
  // once you scroll. Each layer blurs a lower band twice as hard as the last.
  // After Magic UI's Progressive Blur (MIT, Copyright (c) Magic UI; the full
  // licence text is in dither.js).
  const edge = document.createElement("div");
  edge.className = "edge-blur";
  edge.setAttribute("aria-hidden", "true");
  const levels = [0.5, 1, 2, 4, 8, 16], band = 100 / levels.length;
  levels.forEach((px, i) => {
    const layer = document.createElement("i"), at = (n) => (i + n) * band + "%";
    const mask = "linear-gradient(transparent " + at(0) + ", #000 " + at(1) +
      (i < levels.length - 1 ? ", #000 " + at(2) + ", transparent " + at(3) : "") + ")";
    layer.style.cssText = `-webkit-backdrop-filter:blur(${px}px);backdrop-filter:blur(${px}px);-webkit-mask-image:${mask};mask-image:${mask}`;
    edge.appendChild(layer);
  });
  document.body.appendChild(edge);
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  /* ---- smooth scrolling, with a mouse or trackpad; touch keeps its own ---- */
  let smoother = null;
  if (motion && matchMedia("(pointer: fine)").matches) {
    // The smoothed page is moved by a transform, where a sticky bar can't stick.
    // So the bar steps outside it, leaves its space behind, and is held under the
    // announcement until that has scrolled away.
    const bar = $(".nav"), space = document.createElement("div"), news = $(".announce");
    root.classList.add("smooth");
    bar.before(space);
    $("#smooth-wrapper").before(bar);
    const hang = () => (bar.style.top = Math.max(0, (news ? news.offsetHeight : 0) - (smoother ? smoother.scrollTop() : scrollY)) + "px");
    const fitBar = () => { space.style.height = bar.offsetHeight + "px"; hang(); };
    fitBar();
    smoother = ScrollSmoother.create({ smooth: 1.15, onUpdate: () => { hang(); onScroll(); } });
    addEventListener("resize", fitBar);
  }
  // In-page links glide too, and land below the bar.
  const land = (el, glide) => {
    if (smoother) smoother.scrollTo(el, glide, "top 80px");
    else scrollTo({ top: el.getBoundingClientRect().top + scrollY - 80, behavior: glide ? "smooth" : "instant" });
  };
  document.addEventListener("click", (e) => {
    const a = e.target.closest('a[href^="#"]');
    if (!a || a.getAttribute("href").length < 2) return;
    const el = document.getElementById(a.getAttribute("href").slice(1));
    if (!el) return;
    e.preventDefault();
    land(el, !reduce);
    history.replaceState(null, "", a.getAttribute("href"));
  });
  // A link from another page to a section: go once everything is measured.
  if (motion && location.hash.length > 1) addEventListener("load", () => {
    const el = document.getElementById(location.hash.slice(1));
    if (el) requestAnimationFrame(() => { ScrollTrigger.refresh(); land(el, false); });
  });

  /* ---- reveals and count-ups ---- */
  const count = (el) => {
    const final = el.textContent, m = final.match(/[\d,]+/);
    if (!m) return;
    // data-count="69" starts from 69; data-mb counts megabytes, so a big start
    // reads in GB on the way down. Digits change in place, nothing moves, so
    // this runs with reduced motion too.
    const n = +m[0].replace(/,/g, ""), from = +el.dataset.count || 0, dur = 4800;
    const size = (mb) => (mb >= 1000 ? (mb / 1000).toFixed(1) + " GB" : (mb > 100 ? Math.round(mb / 10) * 10 : Math.round(mb)) + " MB");
    let t0 = 0, shown = 0;
    el.style.fontVariantNumeric = "tabular-nums";
    const step = (t) => {
      t0 = t0 || t;
      const p = clamp((t - t0) / dur, 0, 1);
      // A calm glide: eases in and out, and the digits turn over about 16
      // times a second, slow enough to read rather than whirr.
      if (p < 1 && shown && t - shown < 60) { requestAnimationFrame(step); return; }
      shown = t;
      const v = from + (n - from) * (0.5 - Math.cos(Math.PI * p) / 2);
      el.textContent = "mb" in el.dataset ? size(v) : final.replace(m[0], Math.round(v).toLocaleString("en-US"));
      if (p < 1) requestAnimationFrame(step); else el.textContent = final;
    };
    step(performance.now());
  };
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      en.target.classList.add("in");
      $$("[data-count]", en.target).forEach(count);
      io.unobserve(en.target);
    }
  }, { threshold: 0, rootMargin: "0px 0px 8% 0px" });
  $$("[data-stagger]").forEach((g) => [...g.children].forEach((c, i) => { c.classList.add("rv"); c.style.setProperty("--d", i * 0.05 + "s"); }));
  $$(".rv").forEach((el) => io.observe(el));

  if (motion) {
    /* ---- the workflow: its headline holds still while the steps fly past ---- */
    // The section is pinned and scrolling moves the row of steps sideways, while
    // each picture drifts inside its frame. After the pinned gallery on
    // studiomarcar.com. Short screens keep the plain grid. This comes before the
    // headlines, as pinning makes the page below it longer.
    const flow = $("#workflow");
    gsap.matchMedia().add("(min-height: 620px)", () => {
      const row = $(".steps", flow), cards = [...row.children], end = cards[cards.length - 1];
      flow.classList.add("fly");
      // Stops with the last step in the middle of the screen.
      const travel = () => Math.max(0, end.offsetLeft + end.offsetWidth / 2 - innerWidth / 2);
      const fly = gsap.to(row, {
        x: () => -travel(), ease: "none",
        scrollTrigger: { trigger: flow, start: "top top", end: () => "+=" + travel(), pin: true, scrub: 0.5, invalidateOnRefresh: true },
      });
      cards.forEach((card) => gsap.fromTo($("img", card), { xPercent: -6 }, {
        xPercent: 6, ease: "none",
        scrollTrigger: { trigger: card, containerAnimation: fly, start: "left right", end: "right left", scrub: true },
      }));
      return () => flow.classList.remove("fly");
    });

    /* ---- section headlines rise into place letter by letter ---- */
    // Each word masks its letters. SplitText labels the heading with its plain
    // text, so screen readers get whole words.
    $$("main section:not(.hero) h2").forEach((h) => {
      h.classList.add("rises");
      SplitText.create(h, {
        type: "words,chars", mask: "words", wordsClass: "word", autoSplit: true,
        onSplit: (s) => gsap.from(s.chars, {
          yPercent: 125, rotation: 7, transformOrigin: "0 100%", duration: 1.1, ease: "power4.out", stagger: 0.02,
          scrollTrigger: { trigger: h, start: "top 86%", once: true },
        }),
      });
    });
    // An opened answer pushes everything below it down.
    $$(".faq details").forEach((d) => d.addEventListener("toggle", () => ScrollTrigger.refresh()));
  }

  /* ---- the hero's rotating word ---- */
  const pill = $(".pill");
  if (pill) {
    const words = $$("span", pill);
    let i = 0;
    const fit = () => {
      const pad = parseFloat(getComputedStyle(pill).paddingLeft) * 2;
      pill.style.width = words[i].getBoundingClientRect().width + pad + 2 + "px";
    };
    words.forEach((w) => (w.style.justifySelf = "center"));
    fit();
    addEventListener("resize", fit);
    if (document.fonts) document.fonts.ready.then(fit);
    if (!reduce) setInterval(() => {
      if (document.hidden) return;
      const old = words[i];
      old.classList.remove("on"); old.classList.add("out");
      setTimeout(() => old.classList.remove("out"), 700);
      i = (i + 1) % words.length;
      words[i].classList.add("on");
      fit();
    }, 3400); // long enough to read the word once its underline is drawn
  }

  /* ---- hero slider ---- */
  const stage = $(".stage");
  if (stage) {
    const clip = $(".track-clip", stage), track = $(".track", stage), slides = $$(".slide", stage), chips = $$(".chip", stage);
    // Each slide stays up until its video has played to the end, then the next
    // one comes forward; a chip, an arrow or a drag jumps there right away.
    const FALLBACK = 7000; // for a slide whose video can't play
    let at = 0, shown = -1, timer = 0, visible = true;
    const vid = (k) => $("video", slides[k]);
    const offset = (k) => slides[k].offsetLeft - (clip.clientWidth - slides[k].offsetWidth) / 2;
    const go = (k) => {
      at = (k + slides.length) % slides.length;
      const changed = at !== shown;
      shown = at;
      clearTimeout(timer);
      track.style.transform = `translate3d(${-offset(at)}px,0,0)`;
      slides.forEach((s, j) => {
        s.classList.toggle("on", j === at);
        s.setAttribute("aria-hidden", j === at ? "false" : "true");
        const v = vid(j);
        if (!v) return;
        // The next slide's video starts loading so it is ready in time.
        if (j === (at + 1) % slides.length && v.preload === "none") v.preload = "auto";
        if (j !== at || !visible) { v.pause(); return; }
        if (changed) v.currentTime = 0;
        v.play().catch(() => { timer = setTimeout(() => go(at + 1), FALLBACK); });
      });
      chips.forEach((c, j) => {
        c.classList.toggle("on", j === at);
        c.setAttribute("aria-selected", j === at);
      });
      if (!vid(at) && visible) timer = setTimeout(() => go(at + 1), FALLBACK);
    };
    slides.forEach((s, j) => {
      const v = vid(j);
      if (v) v.addEventListener("ended", () => { if (j === at) go(at + 1); });
    });
    // The active chip's line fills as its video plays.
    const fill = () => {
      const v = vid(at), bar = chips[at] && $(".bar-fill", chips[at]);
      if (bar) bar.style.width = v && v.duration ? (v.currentTime / v.duration) * 100 + "%" : "0%";
      chips.forEach((c, j) => { if (j !== at) $(".bar-fill", c).style.width = "0%"; });
      requestAnimationFrame(fill);
    };
    requestAnimationFrame(fill);
    chips.forEach((c, j) => c.addEventListener("click", () => go(j)));
    $(".arrow.prev", stage).addEventListener("click", () => go(at - 1));
    $(".arrow.next", stage).addEventListener("click", () => go(at + 1));
    new IntersectionObserver(([en]) => { visible = en.isIntersecting; go(at); }, { threshold: 0.25 }).observe(stage);
    addEventListener("resize", () => go(at));

    // Drag or swipe between slides; a click on a side slide brings it forward.
    let x0 = null, dx = 0;
    track.addEventListener("pointerdown", (e) => { x0 = e.clientX; dx = 0; track.classList.add("dragging"); track.setPointerCapture(e.pointerId); });
    track.addEventListener("pointermove", (e) => {
      if (x0 === null) return;
      dx = e.clientX - x0;
      track.style.transform = `translate3d(${-offset(at) + dx}px,0,0)`;
    });
    const end = (e) => {
      if (x0 === null) return;
      track.classList.remove("dragging");
      x0 = null;
      if (Math.abs(dx) > 60) return go(at + (dx < 0 ? 1 : -1));
      const hit = slides.findIndex((s) => { const r = s.getBoundingClientRect(); return e.clientX >= r.left && e.clientX <= r.right; });
      go(hit >= 0 ? hit : at);
    };
    track.addEventListener("pointerup", end);
    track.addEventListener("pointercancel", end);
    stage.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") go(at + 1);
      if (e.key === "ArrowLeft") go(at - 1);
    });
    requestAnimationFrame(() => go(0));
  }

  /* ---- editor tabs ---- */
  const editor = $(".editor");
  if (editor) {
    const tabs = $$(".tab", editor), panes = $$(".panes img", editor);
    tabs.forEach((t, j) => t.addEventListener("click", () => {
      tabs.forEach((x, k) => { x.classList.toggle("on", k === j); x.setAttribute("aria-selected", k === j); });
      panes.forEach((p, k) => p.classList.toggle("on", k === j));
    }));
  }

  /* ---- marquees loop: the list is doubled so the seam never shows ---- */
  if (!reduce) $$(".marquee ul").forEach((ul) => {
    [...ul.children].forEach((li) => { const c = li.cloneNode(true); c.setAttribute("aria-hidden", "true"); ul.appendChild(c); });
  });

  /* ---- the strip of video kinds: Magic UI's Animated List, sideways ---- */
  // It starts empty when it scrolls into view. Each card pops in on the left and
  // pushes the row along; once all are in, the last one keeps coming back round
  // to the front. After that it waits while the pointer is on it or someone has
  // scrolled it by hand. It runs with reduced motion too: small, slow moves.
  const strip = $(".strip");
  if (strip) {
    const row = $("ul", strip), hidden = [...row.children];
    row.style.minHeight = row.offsetHeight + "px";
    hidden.forEach((card) => (card.style.display = "none"));
    let seen = false, timer = 0;
    const next = () => {
      const building = hidden.length > 0;
      timer = setTimeout(next, building ? 750 : 2200);
      if (document.hidden || (!building && (strip.matches(":hover") || strip.scrollLeft > 4))) return;
      const card = hidden.pop() || row.lastElementChild;
      card.style.display = "";
      row.prepend(card);
      const w = card.offsetWidth + 14, glide = { duration: building ? 700 : 1000, easing: "cubic-bezier(.3, .7, .1, 1)" };
      row.animate([{ transform: `translateX(${-w}px)` }, { transform: "none" }], glide);
      card.animate([{ transform: `translateX(${w}px) scale(0)`, opacity: 0 }, { transform: "none", opacity: 1 }], glide);
    };
    new IntersectionObserver(([en]) => {
      if (en.isIntersecting === seen) return;
      seen = en.isIntersecting;
      clearTimeout(timer);
      if (seen) timer = setTimeout(next, 250);
    }, { threshold: 0.4 }).observe(strip);
  }

  /* ---- cards catch a little light where the pointer is ---- */
  document.addEventListener("pointermove", (e) => {
    const c = e.target.closest && e.target.closest(".card");
    if (!c) return;
    const r = c.getBoundingClientRect();
    c.style.setProperty("--mx", e.clientX - r.left + "px");
    c.style.setProperty("--my", e.clientY - r.top + "px");
  }, { passive: true });

  /* ---- the YouTube video opens in a dialog over the page ---- */
  // After Magic UI's Hero Video Dialog, on the browser's own <dialog>, which
  // brings Escape, the focus trap and focus return. Pressing play asks once:
  // subscribe (YouTube's own prompt opens in a new tab) or just play. Nothing
  // loads from YouTube before that, and closing removes the player.
  $$(".yt-facade").forEach((b) => b.addEventListener("click", () => {
    const box = document.createElement("dialog");
    box.className = "yt-dialog";
    box.setAttribute("aria-label", b.getAttribute("aria-label").replace(/^Play the video: /, ""));
    box.innerHTML = '<div class="yt-frame"><button type="button" class="yt-close" aria-label="Close video">' +
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg></button>' +
      '<div class="yt-screen"><div class="yt-ask"><p><b>Subscribe first?</b><span>Builds, streams and what ClipMint does next. It\'s free.</span></p>' +
      '<a class="yt-sub" target="_blank" rel="noopener"><svg aria-hidden="true"><use href="#i-yt"/></svg>Subscribe and play</a>' +
      '<button type="button" class="yt-skip">Just play</button></div></div></div>';
    const screen = $(".yt-screen", box), sub = $(".yt-sub", box);
    screen.prepend($("img", b).cloneNode());
    sub.href = b.dataset.sub;
    const play = () => {
      const f = document.createElement("iframe");
      f.src = "https://www.youtube-nocookie.com/embed/" + b.dataset.yt + "?autoplay=1&rel=0";
      f.title = box.getAttribute("aria-label");
      f.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
      f.allowFullscreen = true;
      screen.replaceChildren(f);
      f.focus();
    };
    let closing = false;
    const close = () => {
      if (closing) return;
      closing = true;
      box.classList.remove("open");
      setTimeout(() => { box.close(); box.remove(); }, 260);
    };
    sub.addEventListener("click", play);
    $(".yt-skip", box).addEventListener("click", play);
    $(".yt-close", box).addEventListener("click", close);
    box.addEventListener("click", (e) => { if (e.target === box) close(); });
    box.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
    // The page behind stays where it is.
    for (const type of ["wheel", "touchmove"]) {
      box.addEventListener(type, (e) => { e.preventDefault(); e.stopPropagation(); }, { passive: false });
    }
    document.body.appendChild(box);
    box.showModal();
    sub.focus({ preventScroll: true });
    box.getBoundingClientRect(); // so the opening has a start to move from
    box.classList.add("open");
  }));

  /* ---- confetti from the button when a download starts ---- */
  // Only on links to a file; the download itself is never touched. The idea is
  // Magic UI's Confetti, drawn here so no library is needed. It flies with reduced
  // motion too: it is short, and only ever answers a click.
  const COLORS = ["#ff0033", "#ff4d6d", "#ff8fa3", "#c80029", "#ffffff"];
  let sky = null, bits = [], confettiRaf = 0, confettiT = 0;
  const paintConfetti = (t) => {
    const dt = Math.min(confettiT ? (t - confettiT) / 16.7 : 1, 3), ctx = sky.getContext("2d");
    confettiT = t;
    ctx.clearRect(0, 0, innerWidth, innerHeight);
    for (const b of bits) {
      b.age += dt;
      b.x += (b.vx + Math.sin(b.age * 0.1 + b.phase) * 0.7) * dt;
      b.y += (b.vy + 3) * dt;
      b.vx *= Math.pow(0.92, dt);
      b.vy *= Math.pow(0.92, dt);
      b.turn += b.spin * dt;
      ctx.save();
      ctx.globalAlpha = clamp((b.life - b.age) / 40, 0, 1);
      ctx.translate(b.x, b.y);
      ctx.rotate(b.turn);
      ctx.scale(1, Math.cos(b.turn * 1.7 + b.phase)); // the piece tumbles
      ctx.fillStyle = b.color;
      if (b.round) { ctx.beginPath(); ctx.arc(0, 0, b.size / 2, 0, 7); ctx.fill(); }
      else ctx.fillRect(-b.size / 2, -b.size / 3, b.size, b.size / 1.5);
      ctx.restore();
    }
    bits = bits.filter((b) => b.age < b.life && b.y < innerHeight + 30);
    if (bits.length) { confettiRaf = requestAnimationFrame(paintConfetti); return; }
    sky.remove();
    sky = null;
    confettiRaf = 0;
  };
  const confetti = (el) => {
    const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (!sky) {
      const dpr = Math.min(devicePixelRatio || 1, 2);
      sky = document.createElement("canvas");
      sky.className = "confetti";
      sky.setAttribute("aria-hidden", "true");
      sky.width = innerWidth * dpr;
      sky.height = innerHeight * dpr;
      sky.style.cssText = `width:${innerWidth}px;height:${innerHeight}px`;
      sky.getContext("2d").scale(dpr, dpr);
      document.body.appendChild(sky);
    }
    const rand = (a, b) => a + Math.random() * (b - a);
    const n = bits.length > 300 ? 0 : 120; // eager clicking stays light
    for (let i = 0; i < n; i++) {
      const angle = rand(-0.92, -0.08) * Math.PI, speed = rand(10, 34);
      bits.push({
        x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed,
        turn: rand(0, 6.3), spin: rand(-0.18, 0.18), phase: rand(0, 6.3), age: 0, life: rand(110, 190),
        size: rand(7, 13), round: Math.random() < 0.25, color: COLORS[i % COLORS.length],
      });
    }
    if (!confettiRaf) { confettiT = 0; confettiRaf = requestAnimationFrame(paintConfetti); }
  };
  $$('a[href*="/releases/latest/download/"]').forEach((a) => a.addEventListener("click", () => confetti(a)));

  /* ---- one FAQ answer open at a time ---- */
  $$(".faq details").forEach((d) => d.addEventListener("toggle", () => {
    if (d.open) $$(".faq details").forEach((o) => { if (o !== d) o.open = false; });
  }));
})();

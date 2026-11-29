/* Interactive foggy glass condensation + falling droplets + scenery domain switcher */

(function () {
  const DOMAIN_PROFILES = {
    waterpipeline: {
      title: "Water Pipeline Corridors",
      badge: "Active Demo · 8 km DI/HDPE",
      stages: "Survey -> Trenching -> Sand Bedding -> Pipe Laying -> Jointing -> Hydrotest -> Backfill",
      sampleText: '"Laid 120m 300mm DI pipe near ch 2+400, dewatering ongoing"',
      extracted: "120 m · laying · CH 2+400 -> PL-02-LAY (96% confidence)",
      image: "/static/images/scene-waterpipeline.png",
    },
    road: {
      title: "Roads & Highways",
      badge: "Linear Chainage Ready",
      stages: "Clearing & Grubbing -> Subgrade -> GSB -> WMM -> DBM -> Bituminous Concrete -> Markings",
      sampleText: '"WMM laying completed 340m RHS between ch 4+200 and 4+540"',
      extracted: "340 m · laying · CH 4+200..4+540 -> RD-03-WMM",
      image: "/static/images/scene-road.png",
    },
    buildings: {
      title: "Buildings & Vertical Structures",
      badge: "Floor / Zone WBS Ready",
      stages: "Excavation -> Piling & Footings -> RCC Columns & Slabs -> Masonry -> MEP -> Finishing",
      sampleText: '"Poured 85 m3 M30 concrete for Tower B 4th floor slab & beams"',
      extracted: "85 m3 · concreting · Tower B / L4 -> BLD-B4-SLAB",
      image: "/static/images/scene-buildings.png",
    },
    bridges: {
      title: "Bridges, Culverts & Flyovers",
      badge: "Pier / Span WBS Ready",
      stages: "Bored Piling -> Pile Cap -> Pier Shaft -> Pier Cap -> Girder Launching -> Deck Slab",
      sampleText: '"Launched 2 PSC girders on Pier P4-P5 span, bearing grouting done"',
      extracted: "2 nos · girder launching · P4-P5 -> BRG-P4-GRD",
      image: "/static/images/scene-bridges.png",
    },
    metro: {
      title: "Metro, Rail & Tunnels",
      badge: "Track & Viaduct Ready",
      stages: "Segment Casting -> Viaduct Erection -> Track Plinth -> Rail Welding -> OHE -> Signalling",
      sampleText: '"Erected 6 viaduct segments near Pier 42, tensioning complete"',
      extracted: "6 nos · viaduct erection · Pier 42 -> MTR-V42-SEG",
      image: "/static/images/scene-metro.png",
    },
    utilities: {
      title: "Urban Utilities & Drainage",
      badge: "Smart City Grid Ready",
      stages: "Utility Shifting -> Stormwater Box Culvert -> Sewer Line -> Ducting -> Chambers -> Testing",
      sampleText: '"Installed 145m 600mm RCC stormwater drain along Sector 3 avenue"',
      extracted: "145 m · drainage · Sector 3 -> UTL-03-SWD",
      image: "/static/images/hero-infra.png",
    },
  };

  function initDomainSelector() {
    const triggers = document.querySelectorAll("[data-domain-key]");
    const heroImg = document.getElementById("hero-backdrop-img");
    const towerBannerImg = document.getElementById("tower-banner-img");
    const titleEl = document.getElementById("domain-preview-title");
    const badgeEl = document.getElementById("domain-preview-badge");
    const stagesEl = document.getElementById("domain-preview-stages");
    const sampleEl = document.getElementById("domain-preview-sample");
    const extractedEl = document.getElementById("domain-preview-extracted");
    if (!triggers.length || !titleEl) return;

    function swapImage(imgEl, nextSrc) {
      if (!imgEl || !nextSrc || imgEl.dataset.currentSrc === nextSrc) return;
      imgEl.dataset.currentSrc = nextSrc;
      imgEl.style.opacity = "0.25";
      const preload = new Image();
      preload.onload = () => {
        imgEl.src = nextSrc;
        imgEl.style.opacity = "";
      };
      preload.src = nextSrc;
    }

    function selectDomain(key, scrollHero) {
      const data = DOMAIN_PROFILES[key] || DOMAIN_PROFILES.waterpipeline;
      triggers.forEach((el) => {
        el.classList.toggle("active", el.dataset.domainKey === key);
      });
      titleEl.textContent = data.title;
      badgeEl.textContent = data.badge;
      stagesEl.textContent = data.stages;
      sampleEl.textContent = data.sampleText;
      extractedEl.textContent = data.extracted;
      swapImage(heroImg, data.image);
      swapImage(towerBannerImg, data.image);
      if (scrollHero) {
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    }

    triggers.forEach((el) => {
      el.addEventListener("click", () => {
        const shouldScroll = el.dataset.scrollHero === "true";
        selectDomain(el.dataset.domainKey, shouldScroll);
      });
    });
  }

  function initFoggyGlass() {
    const canvas = document.getElementById("foggy-glass-canvas");
    const toggleBtn = document.getElementById("fog-toggle-btn");
    const toggleLabel = document.getElementById("fog-toggle-label");
    if (!canvas) return;

    const ctx = canvas.getContext("2d");
    let width = 0;
    let height = 0;
    let enabled = true;
    let rafId = null;

    const maskCanvas = document.createElement("canvas");
    const maskCtx = maskCanvas.getContext("2d");

    const droplets = [];
    const DROPLET_COUNT = 18;

    function resetMask() {
      if (!width || !height) return;
      maskCanvas.width = width;
      maskCanvas.height = height;
      maskCtx.globalCompositeOperation = "source-over";
      const grad = maskCtx.createRadialGradient(
        width * 0.5,
        height * 0.48,
        Math.min(width, height) * 0.14,
        width * 0.5,
        height * 0.48,
        Math.max(width, height) * 0.72
      );
      grad.addColorStop(0, "rgba(218, 236, 232, 0.14)");
      grad.addColorStop(0.6, "rgba(212, 232, 228, 0.28)");
      grad.addColorStop(1, "rgba(206, 226, 222, 0.42)");
      maskCtx.fillStyle = grad;
      maskCtx.fillRect(0, 0, width, height);
    }

    function spawnDrop(initial) {
      const r = 2.6 + Math.random() * 4.2;
      return {
        x: Math.random() * (width || 1200),
        y: initial ? Math.random() * (height || 800) : -20 - Math.random() * 80,
        r,
        vy: 0.45 + Math.random() * 0.9 + r * 0.12,
        wobble: Math.random() * Math.PI * 2,
      };
    }

    function resize() {
      const rect = canvas.parentElement.getBoundingClientRect();
      width = Math.max(1, Math.floor(rect.width));
      height = Math.max(1, Math.floor(rect.height));
      canvas.width = width;
      canvas.height = height;
      resetMask();
    }

    for (let i = 0; i < DROPLET_COUNT; i++) {
      droplets.push(spawnDrop(true));
    }

    function wipeAt(clientX, clientY) {
      if (!enabled) return;
      const rect = canvas.getBoundingClientRect();
      const x = clientX - rect.left;
      const y = clientY - rect.top;
      maskCtx.save();
      maskCtx.globalCompositeOperation = "destination-out";
      const g = maskCtx.createRadialGradient(x, y, 4, x, y, 54);
      g.addColorStop(0, "rgba(0,0,0,0.42)");
      g.addColorStop(1, "rgba(0,0,0,0)");
      maskCtx.fillStyle = g;
      maskCtx.beginPath();
      maskCtx.arc(x, y, 54, 0, Math.PI * 2);
      maskCtx.fill();
      maskCtx.restore();
    }

    canvas.addEventListener("pointermove", (e) => wipeAt(e.clientX, e.clientY), { passive: true });
    window.addEventListener("resize", resize);
    resize();

    let frame = 0;
    function tick() {
      ctx.clearRect(0, 0, width, height);
      if (enabled) {
        frame += 1;
        if (frame % 18 === 0) {
          maskCtx.save();
          maskCtx.globalCompositeOperation = "source-over";
          maskCtx.fillStyle = "rgba(218, 236, 232, 0.008)";
          maskCtx.fillRect(0, 0, width, height);
          maskCtx.restore();
        }

        ctx.drawImage(maskCanvas, 0, 0);

        for (const d of droplets) {
          d.wobble += 0.03;
          d.y += d.vy;
          d.x += Math.sin(d.wobble) * 0.18;

          if (d.y > height + 24) {
            Object.assign(d, spawnDrop(false));
          }

          maskCtx.save();
          maskCtx.globalCompositeOperation = "destination-out";
          maskCtx.fillStyle = "rgba(0,0,0,0.08)";
          maskCtx.beginPath();
          maskCtx.arc(d.x, d.y, d.r * 1.15, 0, Math.PI * 2);
          maskCtx.fill();
          maskCtx.restore();

          ctx.save();
          const dg = ctx.createRadialGradient(
            d.x - d.r * 0.3,
            d.y - d.r * 0.3,
            0.5,
            d.x,
            d.y,
            d.r
          );
          dg.addColorStop(0, "rgba(255, 255, 255, 0.72)");
          dg.addColorStop(0.55, "rgba(210, 240, 235, 0.25)");
          dg.addColorStop(1, "rgba(255, 255, 255, 0.06)");
          ctx.fillStyle = dg;
          ctx.beginPath();
          ctx.arc(d.x, d.y, d.r, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        }
      }
      rafId = window.requestAnimationFrame(tick);
    }

    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => {
        enabled = !enabled;
        if (toggleLabel) {
          toggleLabel.textContent = enabled ? "Fog Glass On" : "Fog Glass Off";
        }
        if (enabled) resetMask();
      });
    }

    tick();
    window.addEventListener("beforeunload", () => {
      if (rafId) cancelAnimationFrame(rafId);
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initDomainSelector();
    initFoggyGlass();
  });
})();

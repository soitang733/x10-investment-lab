// Claude X10 Design - Layout adjustments and heading refinement
// Idempotent, no external requests, preserves all handlers

(function() {
  'use strict';

  // Guard against double-run
  if (document.documentElement.dataset.claudeDesignApplied) {
    return;
  }
  document.documentElement.dataset.claudeDesignApplied = 'true';

  // Sentence-case decorative ALL-CAPS kickers; remove empty ones
  function refineKickers() {
    const kickers = document.querySelectorAll('.section-kicker, .eyebrow');
    kickers.forEach(function(kicker) {
      const text = kicker.textContent.trim();
      if (!text) return;
      if (text === text.toUpperCase() && text.length > 2) {
        const lowered = text.charAt(0) + text.slice(1).toLowerCase();
        kicker.textContent = lowered;
      }
    });
  }

  // Restructure hero section for cleaner layout
  function restructureHero() {
    const marketHero = document.querySelector('.market-hero');
    if (!marketHero || marketHero.dataset.claudeRestructured) {
      return;
    }
    marketHero.dataset.claudeRestructured = 'true';

    // Ensure hero panel has proper heading hierarchy
    const heroPanel = marketHero.querySelector('.hero-panel');
    if (heroPanel) {
      const heading = heroPanel.querySelector('.panel-heading');
      if (heading) {
        const kicker = heading.querySelector('.section-kicker');
        if (kicker && !kicker.textContent.trim()) {
          // Add subtle market label if missing
          kicker.textContent = 'Thị trường';
          kicker.style.fontWeight = '600';
          kicker.style.color = 'var(--accent)';
        }
      }
    }
  }

  // Clean up mover rows - remove rank decoration emphasis
  function refineMovers() {
    const moverRows = document.querySelectorAll('.mover-row, .wide-movers .mover-row');
    moverRows.forEach(function(row) {
      const rank = row.querySelector('.mover-rank');
      if (rank) {
        // Make rank subtle number, not decorative circle
        rank.style.fontWeight = '600';
        rank.style.color = 'var(--muted)';
        rank.style.fontSize = '12px';
      }
    });
  }

  // Improve symbol monograms - make them text-based, not decorative circles
  function refineMonograms() {
    const monograms = document.querySelectorAll('.symbol-monogram');
    monograms.forEach(function(monogram) {
      monogram.style.borderRadius = '0';
      monogram.style.fontWeight = '700';
      monogram.style.letterSpacing = '0';
    });
  }

  // Clean up section headings - remove decorative elements
  function refineHeadings() {
    const headings = document.querySelectorAll('.section-heading, .panel-heading');
    headings.forEach(function(heading) {
      const kicker = heading.querySelector('.section-kicker');
      if (kicker) {
        const text = kicker.textContent.trim();
        // Ensure kickers are not all-caps shouting
        if (text && text === text.toUpperCase() && text.length > 2) {
          kicker.style.textTransform = 'none';
          kicker.style.letterSpacing = '0';
          kicker.style.fontWeight = '600';
          kicker.style.fontSize = '12px';
        }
      }
    });
  }

  // Ensure chart containers remain visible and properly sized
  function preserveCharts() {
    const heroChart = document.getElementById('market-hero-chart');
    const originalChart = document.getElementById('original-chart');

    if (heroChart) {
      heroChart.style.removeProperty('height');
      heroChart.style.width = '100%';
      heroChart.style.minWidth = '0';
    }

    if (originalChart) {
      originalChart.style.height = '470px';
      originalChart.style.background = 'var(--panel)';
    }
  }

  // Inject mobile theme toggle button into .top-actions
  function injectMobileTheme() {
    if (document.getElementById('claude-mobile-theme')) return;
    const topActions = document.querySelector('.top-actions');
    if (!topActions) return;
    const themeBtn = document.createElement('button');
    themeBtn.id = 'claude-mobile-theme';
    themeBtn.type = 'button';
    themeBtn.setAttribute('aria-label', 'Đổi giao diện sáng/tối');
    themeBtn.title = 'Đổi giao diện';
    themeBtn.textContent = '◐';
    const existingTheme = document.getElementById('theme');
    themeBtn.addEventListener('click', function() {
      if (existingTheme) existingTheme.click();
    });
    topActions.appendChild(themeBtn);
  }

  // Initialize refinements
  function init() {
    refineKickers();
    restructureHero();
    refineMovers();
    refineMonograms();
    refineHeadings();
    preserveCharts();
    injectMobileTheme();
  }

  // Run on DOM ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  // Run again after a short delay to catch any dynamic content
  setTimeout(init, 100);

})();

/* Reusable hand-guided walkthrough for forms/pages. */
(function (window, document) {
  'use strict';

  function FormGuide(options) {
    options = options || {};
    this.steps = options.steps || [];
    this.totalSteps = options.totalSteps || this.steps.length;
    this.index = 0;
    this.active = false;
    this.skipped = false;
    this.targetEl = null;
    this.currentKey = null;
    this.tooltip = null;
    this.hand = null;
    this.stepEl = null;
    this.textEl = null;
    this.nextBtn = null;
    this.timer = null;
    this.listenersBound = false;
    this.onSkip = typeof options.onSkip === 'function' ? options.onSkip : null;
    this._renderBound = this._render.bind(this);
  }

  FormGuide.prototype._ensureElements = function () {
    if (!this.tooltip) {
      var tip = document.createElement('div');
      tip.className = 'form-guide-tooltip form-guide-hidden';
      tip.setAttribute('role', 'status');
      tip.innerHTML =
        '<span class="form-guide-step"></span>' +
        '<div class="form-guide-text"></div>' +
        '<div class="form-guide-actions">' +
        '<button type="button" class="form-guide-next form-guide-hidden">Siguiente</button>' +
        '<button type="button" class="form-guide-skip">Saltar guía</button>' +
        '</div>';
      document.body.appendChild(tip);

      var hand = document.createElement('div');
      hand.className = 'form-guide-hand form-guide-hidden';
      hand.setAttribute('aria-hidden', 'true');
      hand.textContent = '👆';
      document.body.appendChild(hand);

      this.tooltip = tip;
      this.hand = hand;
      this.stepEl = tip.querySelector('.form-guide-step');
      this.textEl = tip.querySelector('.form-guide-text');
      this.nextBtn = tip.querySelector('.form-guide-next');

      var self = this;
      this.nextBtn.addEventListener('click', function () { self.next(); });
      tip.querySelector('.form-guide-skip').addEventListener('click', function () {
        self.skipped = true;
        self.stop();
        if (self.onSkip) self.onSkip();
      });
    }
  };

  FormGuide.prototype._bindListeners = function () {
    if (this.listenersBound) return;
    window.addEventListener('resize', this._renderBound);
    window.addEventListener('scroll', this._renderBound, true);
    this.listenersBound = true;
  };

  FormGuide.prototype._getTarget = function (step) {
    if (!step) return null;
    if (typeof step.target === 'function') return step.target();
    return document.querySelector(step.target);
  };

  FormGuide.prototype._hideVisuals = function () {
    if (this.targetEl) {
      this.targetEl.classList.remove('form-guide-target');
      this.targetEl = null;
    }
    if (this.tooltip) this.tooltip.classList.add('form-guide-hidden');
    if (this.hand) this.hand.classList.add('form-guide-hidden');
  };

  FormGuide.prototype._render = function () {
    if (!this.active) return;
    var step = this.steps[this.index];
    if (!step) {
      this._hideVisuals();
      return;
    }
    var target = this._getTarget(step);
    if (!target) {
      this._hideVisuals();
      return;
    }
    var rect = target.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) {
      this._hideVisuals();
      return;
    }

    if (this.targetEl !== target) {
      if (this.targetEl) this.targetEl.classList.remove('form-guide-target');
      target.classList.add('form-guide-target');
      this.targetEl = target;
    }

    if (this.currentKey !== step.key) {
      this.currentKey = step.key;
      this.stepEl.textContent = 'Paso ' + step.number + ' de ' + this.totalSteps;
      this.textEl.textContent = step.text;
      var showNext = step.showNext !== false;
      this.nextBtn.classList.toggle('form-guide-hidden', !showNext);
    }

    this.tooltip.classList.remove('form-guide-hidden');
    this.hand.classList.remove('form-guide-hidden');
    this.tooltip.style.visibility = 'hidden';

    var tipRect = this.tooltip.getBoundingClientRect();
    var viewportW = window.innerWidth;
    var viewportH = window.innerHeight;
    var handSize = 46;
    var spaceBelow = viewportH - rect.bottom;
    var putBelow = spaceBelow >= (tipRect.height + handSize + 24);

    this.hand.textContent = putBelow ? '👆' : '👇';
    var handTop = putBelow ? rect.bottom + 4 : rect.top - handSize - 4;
    handTop = Math.max(4, Math.min(viewportH - handSize - 4, handTop));
    var tipTop = putBelow ? handTop + handSize + 2 : handTop - tipRect.height - 2;
    tipTop = Math.max(8, Math.min(viewportH - tipRect.height - 8, tipTop));

    var centerX = rect.left + rect.width / 2;
    var handLeft = Math.max(6, Math.min(viewportW - handSize - 6, centerX - handSize / 2));
    var tipLeft = Math.max(12, Math.min(viewportW - tipRect.width - 12, centerX - tipRect.width / 2));

    this.hand.style.left = handLeft + 'px';
    this.hand.style.top = handTop + 'px';
    this.tooltip.style.left = tipLeft + 'px';
    this.tooltip.style.top = tipTop + 'px';
    this.tooltip.style.visibility = '';
  };

  FormGuide.prototype.start = function (startIndex) {
    if (!this.steps.length) return;
    this._ensureElements();
    this._bindListeners();
    this.active = true;
    this.index = Math.max(0, Math.min(startIndex || 0, this.steps.length - 1));
    this.currentKey = null;
    if (this.timer) clearInterval(this.timer);
    var self = this;
    this.timer = setInterval(function () { self._render(); }, 250);
    this._render();
  };

  FormGuide.prototype.show = function (index) {
    if (!this.active) return;
    this.index = Math.max(0, Math.min(index, this.steps.length - 1));
    this._render();
  };

  FormGuide.prototype.next = function () {
    if (!this.active) return;
    if (this.index < this.steps.length - 1) {
      this.index += 1;
      this._render();
    }
  };

  FormGuide.prototype.currentStep = function () {
    return this.steps[this.index] || null;
  };

  FormGuide.prototype.isActive = function () {
    return !!this.active;
  };

  FormGuide.prototype.stop = function () {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
    this.active = false;
    this._hideVisuals();
  };

  window.FormGuide = FormGuide;
})(window, document);

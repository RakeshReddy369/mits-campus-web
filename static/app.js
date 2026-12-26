/**
 * WEB CAMPUS - FRONTEND ENGINE
 * Reactive state management, live GEMS synchronization, smart safe-bunk prediction,
 * and what-if simulation logic.
 */

class WebCampusApp {
  constructor() {
    this.state = {
      authenticated: false,
      isDemo: false,
      student: null,
      overallAttendance: null,
      overallWithTT: null,
      attendance: [],
      todaysClasses: [],
      weeklyTimetable: {},
      targetPercentage: 75,
      simulations: {},
      currentTab: 'tab-overview',
      selectedTimetableDay: 'All',
      leaveMode: 'single',
      leaveStartDate: '',
      leaveEndDate: '',
      leaveAttendOverrides: {},
      theme: localStorage.getItem('webcampus_theme') || 'theme-dark'
    };

    this.init();
  }

  init() {
    this.applyTheme(this.state.theme);
    this.bindEvents();
    this.checkSavedSession();
    this.registerServiceWorker();
    this.setupPWAInstallPrompt();
  }

  applyTheme(theme) {
    this.state.theme = theme;
    document.body.className = theme;
    const themeIcon = document.getElementById('theme-icon');
    if (themeIcon) {
      themeIcon.textContent = theme === 'theme-dark' ? '☀️' : '🌙';
    }
    localStorage.setItem('webcampus_theme', theme);
  }

  toggleTheme() {
    const newTheme = this.state.theme === 'theme-dark' ? 'theme-light' : 'theme-dark';
    this.applyTheme(newTheme);
  }

  bindEvents() {
    const themeBtn = document.getElementById('theme-toggle');
    if (themeBtn) {
      themeBtn.addEventListener('click', () => this.toggleTheme());
    }

    const loginForm = document.getElementById('form-login');
    if (loginForm) {
      loginForm.addEventListener('submit', (e) => {
        e.preventDefault();
        this.handleLogin();
      });
    }

    const demoBtn = document.getElementById('btn-launch-demo');
    if (demoBtn) {
      demoBtn.addEventListener('click', () => this.handleLaunchDemo());
    }

    const logoutBtn = document.getElementById('btn-logout');
    if (logoutBtn) {
      logoutBtn.addEventListener('click', () => this.handleLogout());
    }

    const refreshBtn = document.getElementById('btn-refresh-data');
    if (refreshBtn) {
      refreshBtn.addEventListener('click', () => this.handleRefresh());
    }

    const globalTarget = document.getElementById('global-target-select');
    if (globalTarget) {
      globalTarget.addEventListener('change', (e) => {
        this.setTargetPercentage(parseFloat(e.target.value));
      });
    }

    const sliderTarget = document.getElementById('slider-target');
    if (sliderTarget) {
      sliderTarget.addEventListener('input', (e) => {
        this.setTargetPercentage(parseFloat(e.target.value));
      });
    }

    const tabButtons = document.querySelectorAll('.tab-btn');
    tabButtons.forEach(btn => {
      btn.addEventListener('click', () => {
        const tabId = btn.getAttribute('data-tab');
        this.switchTab(tabId);
      });
    });

    const dayPills = document.querySelectorAll('.day-pill');
    dayPills.forEach(pill => {
      pill.addEventListener('click', () => {
        dayPills.forEach(p => p.classList.remove('active'));
        pill.classList.add('active');
        this.state.selectedTimetableDay = pill.getAttribute('data-day');
        this.renderTimetable();
      });
    });

    const resetSimBtn = document.getElementById('btn-reset-simulator');
    if (resetSimBtn) {
      resetSimBtn.addEventListener('click', () => this.resetSimulations());
    }

    const leaveModeBtns = document.querySelectorAll('[data-leave-mode]');
    leaveModeBtns.forEach(btn => {
      btn.addEventListener('click', () => {
        this.setLeaveMode(btn.getAttribute('data-leave-mode'));
      });
    });

    const leaveStartInput = document.getElementById('leave-start-date');
    if (leaveStartInput) {
      leaveStartInput.addEventListener('change', (e) => {
        this.state.leaveStartDate = e.target.value;
        if (this.state.leaveMode === 'single' || !this.state.leaveEndDate || this.state.leaveEndDate < e.target.value) {
          this.state.leaveEndDate = e.target.value;
          const endEl = document.getElementById('leave-end-date');
          if (endEl) endEl.value = e.target.value;
        }
        this.state.leaveAttendOverrides = {};
        document.querySelectorAll('[data-quick-leave]').forEach(p => p.classList.remove('active'));
        this.renderLeavePlanner();
      });
    }

    const leaveEndInput = document.getElementById('leave-end-date');
    if (leaveEndInput) {
      leaveEndInput.addEventListener('change', (e) => {
        this.state.leaveEndDate = e.target.value;
        this.state.leaveAttendOverrides = {};
        this.renderLeavePlanner();
      });
    }

    const quickLeavePills = document.querySelectorAll('[data-quick-leave]');
    quickLeavePills.forEach(pill => {
      pill.addEventListener('click', () => {
        this.applyQuickLeaveSelection(pill.getAttribute('data-quick-leave'));
      });
    });

    const resetLeaveBtn = document.getElementById('btn-reset-leave-toggles');
    if (resetLeaveBtn) {
      resetLeaveBtn.addEventListener('click', () => {
        this.state.leaveAttendOverrides = {};
        this.renderLeavePlanner();
      });
    }

    const exportJsonBtn = document.getElementById('btn-export-json');
    if (exportJsonBtn) {
      exportJsonBtn.addEventListener('click', () => this.exportJSON());
    }

    const mobileBtn = document.getElementById('btn-open-mobile-modal');
    if (mobileBtn) {
      mobileBtn.addEventListener('click', () => this.openMobileModal());
    }

    const closeBtn = document.getElementById('btn-close-modal');
    if (closeBtn) {
      closeBtn.addEventListener('click', () => this.closeMobileModal());
    }

    const copyBtn = document.getElementById('btn-copy-mobile-url');
    if (copyBtn) {
      copyBtn.addEventListener('click', () => this.copyMobileUrl());
    }

    const modalBackdrop = document.getElementById('modal-mobile-access');
    if (modalBackdrop) {
      modalBackdrop.addEventListener('click', (e) => {
        if (e.target === modalBackdrop) this.closeMobileModal();
      });
    }

    const pwaInstallBtn = document.getElementById('btn-pwa-install');
    if (pwaInstallBtn) {
      pwaInstallBtn.addEventListener('click', () => this.triggerPWAInstall());
    }

    const modalInstallBtn = document.getElementById('btn-modal-install');
    if (modalInstallBtn) {
      modalInstallBtn.addEventListener('click', () => this.triggerPWAInstall());
    }

    const loginInstallBtn = document.getElementById('btn-login-install');
    if (loginInstallBtn) {
      loginInstallBtn.addEventListener('click', () => this.triggerPWAInstall());
    }

    const nativePromptBtn = document.getElementById('btn-native-prompt');
    if (nativePromptBtn) {
      nativePromptBtn.addEventListener('click', () => this.triggerPWAInstall());
    }

    const closeInstallBtn = document.getElementById('btn-close-install-modal');
    if (closeInstallBtn) {
      closeInstallBtn.addEventListener('click', () => this.closeInstallModal());
    }

    const installModalBackdrop = document.getElementById('modal-install-guide');
    if (installModalBackdrop) {
      installModalBackdrop.addEventListener('click', (e) => {
        if (e.target === installModalBackdrop) this.closeInstallModal();
      });
    }

    const mobileBarInstallBtn = document.getElementById('btn-mobile-bar-install');
    if (mobileBarInstallBtn) {
      mobileBarInstallBtn.addEventListener('click', () => this.triggerPWAInstall());
    }

    const closeScannerHelp = document.getElementById('btn-close-scanner-help');
    if (closeScannerHelp) {
      closeScannerHelp.addEventListener('click', () => {
        const banner = document.getElementById('scanner-help-banner');
        if (banner) banner.style.display = 'none';
      });
    }

    const adminPortalBtn = document.getElementById('btn-admin-portal');
    if (adminPortalBtn) {
      adminPortalBtn.addEventListener('click', (e) => {
        if (window.location.protocol === 'file:') {
          e.preventDefault();
          alert('Open the app via http://localhost:5000 (run.bat) or your Render HTTPS URL—Admin Login does not work on file:// pages.');
          return;
        }
        e.preventDefault();
        this.openAdminModal();
      });
    }

    const closeAdminBtn = document.getElementById('btn-close-admin-modal');
    if (closeAdminBtn) {
      closeAdminBtn.addEventListener('click', () => this.closeAdminModal());
    }

    const adminModalBackdrop = document.getElementById('modal-admin-login');
    if (adminModalBackdrop) {
      adminModalBackdrop.addEventListener('click', (e) => {
        if (e.target === adminModalBackdrop) this.closeAdminModal();
      });
    }

    const toggleAdminPassBtn = document.getElementById('btn-toggle-admin-pass');
    if (toggleAdminPassBtn) {
      toggleAdminPassBtn.addEventListener('click', () => {
        const passInput = document.getElementById('admin-modal-pass');
        if (!passInput) return;
        passInput.type = passInput.type === 'password' ? 'text' : 'password';
        toggleAdminPassBtn.textContent = passInput.type === 'password' ? '👁️' : '🙈';
      });
    }

    const adminLoginForm = document.getElementById('form-admin-login');
    if (adminLoginForm) {
      adminLoginForm.addEventListener('submit', (e) => {
        e.preventDefault();
        this.handleAdminLogin();
      });
    }

    const copyInstallBtn = document.getElementById('btn-copy-install-url');
    if (copyInstallBtn) {
      copyInstallBtn.addEventListener('click', () => {
        const currentUrl = window.location.href;
        navigator.clipboard.writeText(currentUrl).then(() => {
          const txt = document.getElementById('copy-install-text');
          if (txt) {
            const orig = txt.textContent;
            txt.textContent = '✅ Link Copied! Open Chrome & Paste';
            setTimeout(() => { txt.textContent = orig; }, 3000);
          }
        }).catch(() => {
          prompt('Copy this link and open in Chrome:', currentUrl);
        });
      });
    }
  }

  registerServiceWorker() {
    if ('serviceWorker' in navigator) {
      const hadController = !!navigator.serviceWorker.controller;
      let refreshing = false;
      navigator.serviceWorker.addEventListener('controllerchange', () => {
        if (hadController && !refreshing) {
          refreshing = true;
          window.location.reload();
        }
      });

      window.addEventListener('load', () => {
        navigator.serviceWorker
          .register('/sw.js')
          .then((reg) => {
            reg.update();
            console.log('[MITS CAMPUS WEB PWA] Service Worker registered:', reg.scope);
          })
          .catch((err) => {
            console.warn('[MITS CAMPUS WEB PWA] Service Worker registration failed:', err);
          });
      });
    }
  }

  setupPWAInstallPrompt() {
    this.deferredPrompt = null;

    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      this.deferredPrompt = e;

      // Reveal native direct click button inside modal
      const nativeBox = document.getElementById('native-install-prompt-box');
      if (nativeBox) nativeBox.classList.remove('hidden');

      console.log('[MITS CAMPUS WEB PWA] Native install prompt ready.');
    });

    window.addEventListener('appinstalled', () => {
      this.deferredPrompt = null;
      const installBtn = document.getElementById('btn-pwa-install');
      if (installBtn) {
        installBtn.innerHTML = '<span>✅ App Installed</span>';
        installBtn.classList.remove('pwa-install-btn');
      }

      const modalInstallBox = document.getElementById('modal-pwa-install-box');
      if (modalInstallBox) modalInstallBox.classList.add('hidden');

      const loginPwaBanner = document.getElementById('login-pwa-banner');
      if (loginPwaBanner) loginPwaBanner.classList.add('hidden');

      const mobileBar = document.getElementById('mobile-pwa-bottom-bar');
      if (mobileBar) mobileBar.style.display = 'none';

      const scannerBanner = document.getElementById('scanner-help-banner');
      if (scannerBanner) scannerBanner.style.display = 'none';

      this.closeInstallModal();
      console.log('[MITS CAMPUS WEB PWA] App installed successfully!');
    });

    // Detect if app is already running standalone
    if (window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true) {
      const installBtn = document.getElementById('btn-pwa-install');
      if (installBtn) installBtn.classList.add('hidden');

      const loginPwaBanner = document.getElementById('login-pwa-banner');
      if (loginPwaBanner) loginPwaBanner.classList.add('hidden');

      const mobileBar = document.getElementById('mobile-pwa-bottom-bar');
      if (mobileBar) mobileBar.style.display = 'none';

      const scannerBanner = document.getElementById('scanner-help-banner');
      if (scannerBanner) scannerBanner.style.display = 'none';
    }
  }

  async triggerPWAInstall() {
    if (this.deferredPrompt) {
      this.deferredPrompt.prompt();
      const { outcome } = await this.deferredPrompt.userChoice;
      if (outcome === 'accepted') {
        console.log('[Web Campus PWA] User accepted installation prompt');
        this.deferredPrompt = null;
        this.closeInstallModal();
      }
    } else {
      this.openInstallModal();
    }
  }

  openAdminModal() {
    const modal = document.getElementById('modal-admin-login');
    const errBox = document.getElementById('admin-modal-error');
    const passInput = document.getElementById('admin-modal-pass');
    if (errBox) errBox.classList.add('hidden');
    if (modal) modal.classList.remove('hidden');
    if (passInput) {
      passInput.value = '';
      setTimeout(() => passInput.focus(), 50);
    }
  }

  closeAdminModal() {
    const modal = document.getElementById('modal-admin-login');
    if (modal) modal.classList.add('hidden');
  }

  async handleAdminLogin() {
    const userInput = document.getElementById('admin-modal-user');
    const passInput = document.getElementById('admin-modal-pass');
    const errBox = document.getElementById('admin-modal-error');
    const submitBtn = document.getElementById('btn-submit-admin-login');
    const btnText = submitBtn ? submitBtn.querySelector('.btn-text') : null;

    const username = userInput ? userInput.value.trim() : 'admin';
    const password = passInput ? passInput.value : '';

    if (errBox) errBox.classList.add('hidden');
    if (submitBtn) submitBtn.disabled = true;
    if (btnText) btnText.textContent = 'Signing in...';

    try {
      const response = await fetch('/api/admin-login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ username, password })
      });
      const res = await response.json().catch(() => ({}));
      if (response.ok && res.success) {
        if (btnText) btnText.textContent = 'Opening Admin Dashboard...';
        window.location.assign(res.redirect || '/admin');
        return;
      }
      if (errBox) {
        errBox.textContent = res.error || 'Invalid admin username or password.';
        errBox.classList.remove('hidden');
      }
    } catch (err) {
      if (errBox) {
        errBox.textContent = 'Unable to reach server for admin login.';
        errBox.classList.remove('hidden');
      }
    }
    if (submitBtn) submitBtn.disabled = false;
    if (btnText) btnText.textContent = 'Sign In & Open Admin Dashboard';
  }

  openInstallModal() {
    const modal = document.getElementById('modal-install-guide');
    if (modal) modal.classList.remove('hidden');
  }

  closeInstallModal() {
    const modal = document.getElementById('modal-install-guide');
    if (modal) modal.classList.add('hidden');
  }

  renderLocalQRCode(url) {
    const container = document.getElementById('mobile-qrcode-svg');
    const bigUrlDisplay = document.getElementById('big-url-display');
    if (bigUrlDisplay) bigUrlDisplay.textContent = url;

    if (!container) return;
    try {
      if (typeof qrcode === 'function') {
        // errorCorrectLevel: 0 = M (15% error tolerance - easily scans through monitor glare)
        const qr = qrcode(0, 0);
        qr.addData(url);
        qr.make();
        // cellSize = 6, margin = 24 (4 full modules of solid white quiet zone per ISO spec)
        container.innerHTML = qr.createSvgTag(6, 24);
      } else {
        container.innerHTML = `<div style="color:#000;font-size:0.85rem;text-align:center;padding:1rem;">Open on Phone:<br><strong style="font-size:1.1rem;color:#10b981;">${url}</strong></div>`;
      }
    } catch (err) {
      console.warn('QR code generation error:', err);
      container.innerHTML = `<div style="color:#000;font-size:0.85rem;text-align:center;padding:1rem;">Open on Phone:<br><strong style="font-size:1.1rem;color:#10b981;">${url}</strong></div>`;
    }
  }

  async openMobileModal() {
    const modal = document.getElementById('modal-mobile-access');
    const input = document.getElementById('mobile-url-input');

    if (modal) modal.classList.remove('hidden');

    // Immediately render current URL as instant fallback
    const fallbackUrl = `${window.location.protocol}//${window.location.host}`;
    if (input) input.value = fallbackUrl;
    this.renderLocalQRCode(fallbackUrl);

    if (window.location.protocol === 'https:') {
      return;
    }

    try {
      const res = await fetch('/api/network-info');
      const info = await res.json();
      const mobileUrl = info.mobileUrl || fallbackUrl;
      if (input) input.value = mobileUrl;
      this.renderLocalQRCode(mobileUrl);
    } catch (e) {
      // fallback already rendered
    }
  }

  closeMobileModal() {
    const modal = document.getElementById('modal-mobile-access');
    if (modal) modal.classList.add('hidden');
  }

  copyMobileUrl() {
    const input = document.getElementById('mobile-url-input');
    const btnText = document.getElementById('copy-btn-text');
    if (input) {
      input.select();
      navigator.clipboard.writeText(input.value).then(() => {
        if (btnText) {
          const original = btnText.textContent;
          btnText.textContent = '✅ Copied!';
          setTimeout(() => {
            btnText.textContent = original;
          }, 2000);
        }
      }).catch(() => {
        document.execCommand('copy');
      });
    }
  }

  checkSavedSession() {
    const saved = localStorage.getItem('webcampus_data');
    if (saved) {
      try {
        const parsed = jsonParseSafe(saved);
        if (parsed && parsed.student) {
          if (parsed.student.department) delete parsed.student.department;
          if (parsed.student.branch) delete parsed.student.branch;
          if (parsed.student.year) delete parsed.student.year;
          this.loadStudentPayload(parsed);
          return;
        }
      } catch (e) {
        localStorage.removeItem('webcampus_data');
      }
    }
  }

  async handleLogin() {
    const usernameInput = document.getElementById('input-username');
    const passwordInput = document.getElementById('input-password');
    const targetInput = document.getElementById('input-target');
    const rememberInput = document.getElementById('input-remember');
    const errorAlert = document.getElementById('login-error');
    const spinner = document.getElementById('login-spinner');
    const btnText = document.querySelector('#btn-submit-login .btn-text');

    errorAlert.classList.add('hidden');
    spinner.classList.remove('hidden');
    btnText.textContent = 'Connecting to GEMS...';

    const username = usernameInput.value.trim();
    const password = passwordInput.value;
    const target = parseFloat(targetInput.value) || 75;

    try {
      const response = await fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password, target })
      });

      const res = await response.json();

      if (response.ok && res.success && res.data) {
        if (rememberInput.checked) {
          localStorage.setItem('webcampus_data', JSON.stringify(res.data));
          localStorage.setItem('webcampus_creds', JSON.stringify({ username, password }));
        }
        this.loadStudentPayload(res.data);
      } else {
        errorAlert.textContent = res.error || 'Login failed. Please check your credentials or GEMS server status.';
        errorAlert.classList.remove('hidden');
      }
    } catch (err) {
      errorAlert.textContent = 'Unable to reach Web Campus server. Please try again.';
      errorAlert.classList.remove('hidden');
    } finally {
      spinner.classList.add('hidden');
      btnText.textContent = 'Log In with GEMS';
    }
  }

  async handleLaunchDemo() {
    const targetInput = document.getElementById('input-target');
    const target = targetInput ? parseFloat(targetInput.value) || 75 : 75;

    try {
      const response = await fetch(`/api/demo?target=${target}`);
      const data = await response.json();
      if (data && data.success) {
        this.loadStudentPayload(data);
      }
    } catch (err) {
      alert('Error launching demo mode. Please verify the server is running.');
    }
  }

  handleLogout() {
    localStorage.removeItem('webcampus_data');
    localStorage.removeItem('webcampus_creds');
    this.state.authenticated = false;
    this.state.student = null;
    this.state.attendance = [];
    this.state.todaysClasses = [];

    document.getElementById('view-login').classList.remove('hidden');
    document.getElementById('view-dashboard').classList.add('hidden');
    document.getElementById('nav-student-profile').classList.add('hidden');
    document.getElementById('btn-logout').classList.add('hidden');
  }

  async handleRefresh() {
    const refreshIcon = document.getElementById('refresh-icon');
    refreshIcon.style.animation = 'spin 0.8s linear infinite';

    if (this.state.isDemo) {
      await this.handleLaunchDemo();
      refreshIcon.style.animation = 'none';
      return;
    }

    const savedCreds = localStorage.getItem('webcampus_creds');
    if (savedCreds) {
      try {
        const { username, password } = JSON.parse(savedCreds);
        const response = await fetch('/api/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username, password, target: this.state.targetPercentage })
        });
        const res = await response.json();
        if (res.success && res.data) {
          localStorage.setItem('webcampus_data', JSON.stringify(res.data));
          this.loadStudentPayload(res.data);
        }
      } catch (err) {
        console.error('Refresh error:', err);
      }
    }
    refreshIcon.style.animation = 'none';
  }

  loadStudentPayload(data) {
    this.state.authenticated = true;
    this.state.isDemo = !!data.isDemo;
    this.state.student = data.student ? { ...data.student } : null;
    if (this.state.student) {
      delete this.state.student.department;
      delete this.state.student.branch;
      delete this.state.student.year;
    }
    this.state.overallAttendance = data.overallAttendance;
    this.state.overallWithTT = data.overallWithTT;
    this.state.attendance = data.attendance || [];
    this.state.todaysClasses = data.todaysClasses || [];
    this.state.weeklyTimetable = data.weeklyTimetable || {};
    this.state.targetPercentage = data.targetPercentage || 75;

    this.resetSimulations();

    document.getElementById('view-login').classList.add('hidden');
    document.getElementById('view-dashboard').classList.remove('hidden');
    document.getElementById('nav-student-profile').classList.remove('hidden');
    document.getElementById('btn-logout').classList.remove('hidden');

    document.getElementById('nav-student-name').textContent = data.student.name || 'Student';
    document.getElementById('nav-student-usn').textContent = data.student.usn || data.student.id || '';
    const initials = (data.student.name || 'S').split(' ').map(n => n[0]).join('').substring(0, 2).toUpperCase();
    document.getElementById('nav-avatar').textContent = initials;

    const globalTarget = document.getElementById('global-target-select');
    if (globalTarget) globalTarget.value = String(Math.round(this.state.targetPercentage));

    const sliderTarget = document.getElementById('slider-target');
    if (sliderTarget) sliderTarget.value = String(Math.round(this.state.targetPercentage));

    const lblSlider = document.getElementById('lbl-target-slider');
    if (lblSlider) lblSlider.textContent = `${Math.round(this.state.targetPercentage)}%`;

    const demoChip = document.getElementById('demo-indicator-chip');
    if (demoChip) {
      demoChip.style.display = this.state.isDemo ? 'inline-block' : 'none';
    }

    document.getElementById('hero-student-name').textContent = data.student.name;
    document.getElementById('hero-student-details').textContent = data.student.usn ? `${data.student.usn} • MITS IMS Student Portal` : 'MITS IMS Student Portal';

    const syncDate = data.lastUpdated ? new Date(data.lastUpdated).toLocaleTimeString() : 'Just now';
    document.getElementById('hero-sync-time').textContent = `🕒 Synced ${syncDate}`;

    const hasLiveCredit = this.state.attendance.some(s => s.gemsPendingSync);
    const liveAlert = document.getElementById('live-credit-alert');
    if (liveAlert) {
      if (hasLiveCredit) {
        liveAlert.classList.remove('hidden');
      } else {
        liveAlert.classList.add('hidden');
      }
    }

    this.renderDashboard();
    this.renderSubjects();
    this.renderSimulator();
    this.renderTimetable();
    this.renderLeavePlanner();
    this.renderReport();
  }

  setTargetPercentage(newTarget) {
    this.state.targetPercentage = newTarget;

    const globalTarget = document.getElementById('global-target-select');
    if (globalTarget) globalTarget.value = String(Math.round(newTarget));

    const sliderTarget = document.getElementById('slider-target');
    if (sliderTarget) sliderTarget.value = String(Math.round(newTarget));

    const lblSlider = document.getElementById('lbl-target-slider');
    if (lblSlider) lblSlider.textContent = `${Math.round(newTarget)}%`;

    this.state.attendance = this.state.attendance.map(s => {
      const insights = this.calculateSubjectInsights(s.attended, s.conducted, newTarget);
      return {
        ...s,
        percentage: insights.percentage,
        safeBunks: insights.safeBunks,
        classesNeeded: insights.classesNeeded,
        badgeColor: insights.badgeColor,
        message: insights.message
      };
    });

    if (this.state.overallAttendance) {
      const offInsights = this.calculateSubjectInsights(
        this.state.overallAttendance.attended,
        this.state.overallAttendance.conducted,
        newTarget
      );
      this.state.overallAttendance.safeBunks = offInsights.safeBunks;
      this.state.overallAttendance.classesNeeded = offInsights.classesNeeded;
      this.state.overallAttendance.badgeColor = offInsights.badgeColor;
    }

    if (this.state.overallWithTT) {
      const allInsights = this.calculateSubjectInsights(
        this.state.overallWithTT.attended,
        this.state.overallWithTT.conducted,
        newTarget
      );
      this.state.overallWithTT.safeBunks = allInsights.safeBunks;
      this.state.overallWithTT.classesNeeded = allInsights.classesNeeded;
    }

    this.renderDashboard();
    this.renderSubjects();
    this.updateSimulatorCalculations();
    this.renderLeavePlanner();
    this.renderReport();
  }

  calculateSubjectInsights(attended, conducted, targetPct) {
    if (conducted === 0) {
      return { percentage: 0, safeBunks: 0, classesNeeded: 0, badgeColor: 'gray', message: 'No classes conducted yet.' };
    }
    const pct = round((attended / conducted) * 100, 2);
    const t = targetPct / 100.0;

    if (pct >= targetPct) {
      const safeBunks = Math.max(0, Math.floor((attended - t * conducted) / t));
      const badgeColor = pct >= 80 ? 'green' : 'teal';
      const message = safeBunks > 0
        ? `Safe to miss ${safeBunks} more class${safeBunks !== 1 ? 'es' : ''} (≥${Math.round(targetPct)}%).`
        : `At the margin! Don't miss next class to stay ≥${Math.round(targetPct)}%.`;
      return { percentage: pct, safeBunks, classesNeeded: 0, badgeColor, message };
    } else {
      let needed = 0;
      if (t >= 1.0) needed = 999;
      else needed = Math.max(1, Math.ceil((t * conducted - attended) / (1.0 - t)));
      const badgeColor = pct >= 65 ? 'orange' : 'red';
      const message = `Need to attend next ${needed} consecutive class${needed !== 1 ? 'es' : ''} to reach ${Math.round(targetPct)}%.`;
      return { percentage: pct, safeBunks: 0, classesNeeded: needed, badgeColor, message };
    }
  }

  switchTab(tabId) {
    this.state.currentTab = tabId;

    const tabButtons = document.querySelectorAll('.tab-btn');
    tabButtons.forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-tab') === tabId);
    });

    const panes = document.querySelectorAll('.tab-pane');
    panes.forEach(pane => {
      pane.classList.toggle('active', pane.id === tabId);
    });
  }

  renderDashboard() {
    const off = this.state.overallAttendance || { percentage: 0, attended: 0, conducted: 0, safeBunks: 0, classesNeeded: 0 };
    const all = this.state.overallWithTT || { percentage: 0, attended: 0, conducted: 0 };

    document.getElementById('kpi-official-pct').textContent = `${off.percentage}%`;
    const offBar = document.getElementById('kpi-official-bar');
    if (offBar) {
      offBar.style.width = `${Math.min(100, off.percentage)}%`;
      offBar.style.background = off.percentage >= this.state.targetPercentage ? 'var(--emerald)' : (off.percentage >= 65 ? 'var(--amber)' : 'var(--rose)');
    }
    const offBadge = document.getElementById('kpi-official-status');
    if (offBadge) {
      offBadge.textContent = off.percentage >= this.state.targetPercentage ? 'On Track' : (off.percentage >= 65 ? 'Warning' : 'Critical');
      offBadge.className = `kpi-badge ${off.percentage >= this.state.targetPercentage ? 'badge-green' : (off.percentage >= 65 ? 'badge-orange' : 'badge-red')}`;
    }
    document.getElementById('kpi-official-ratio').textContent = `${off.attended} / ${off.conducted} Core Classes`;
    const offBunkAdvice = document.getElementById('kpi-official-bunk');
    if (offBunkAdvice) {
      if (off.safeBunks > 0) {
        offBunkAdvice.textContent = `🛡️ Safe to miss ${off.safeBunks} classes`;
        offBunkAdvice.className = 'bunk-advice';
      } else if (off.classesNeeded > 0) {
        offBunkAdvice.textContent = `⚠️ Need +${off.classesNeeded} classes for ${Math.round(this.state.targetPercentage)}%`;
        offBunkAdvice.className = 'bunk-advice danger';
      } else {
        offBunkAdvice.textContent = '⚡ At exact threshold';
        offBunkAdvice.className = 'bunk-advice warning';
      }
    }

    document.getElementById('kpi-overall-pct').textContent = `${all.percentage}%`;
    const allBar = document.getElementById('kpi-overall-bar');
    if (allBar) {
      allBar.style.width = `${Math.min(100, all.percentage)}%`;
      allBar.style.background = all.percentage >= this.state.targetPercentage ? 'var(--emerald)' : 'var(--amber)';
    }
    document.getElementById('kpi-overall-ratio').textContent = `${all.attended} / ${all.conducted} Total Classes`;
    const allStatus = document.getElementById('kpi-overall-status');
    if (allStatus) {
      allStatus.textContent = all.percentage >= this.state.targetPercentage ? 'Safe' : 'Watch Out';
      allStatus.className = `kpi-badge ${all.percentage >= this.state.targetPercentage ? 'badge-green' : 'badge-orange'}`;
    }

    const todayList = this.state.todaysClasses || [];
    document.getElementById('kpi-today-count').textContent = todayList.length;
    const presentToday = todayList.filter(c => (c.status || '').toLowerCase() === 'present').length;
    const todayBadge = document.getElementById('kpi-today-present-count');
    if (todayBadge) {
      todayBadge.textContent = `${presentToday} Marked Present`;
      todayBadge.className = presentToday > 0 ? 'kpi-badge badge-green' : 'kpi-badge badge-gray';
    }
    document.getElementById('kpi-today-ratio').textContent = `${todayList.length} Periods Scheduled Today`;
    document.getElementById('today-date-label').textContent = new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' });

    this.renderTodayClassesList();
    this.renderQuickSubjects();
  }

  renderTodayClassesList() {
    const container = document.getElementById('today-classes-container');
    if (!container) return;

    if (!this.state.todaysClasses || this.state.todaysClasses.length === 0) {
      container.innerHTML = `
        <div style="grid-column: 1 / -1; padding: 2rem; text-align: center; color: var(--text-muted); background: var(--bg-secondary); border-radius: var(--radius-md);">
          <span style="font-size: 2rem; display: block; margin-bottom: 0.5rem;">🎉</span>
          <strong>No classes scheduled for today!</strong>
          <p style="font-size: 0.85rem; margin-top: 0.25rem;">Enjoy your break or consult the weekly timetable.</p>
        </div>
      `;
      return;
    }

    container.innerHTML = this.state.todaysClasses.map(cls => {
      const st = (cls.status || 'Not Updated').trim();
      let statusClass = 'not-updated';
      let badgeHtml = '<span class="period-status-chip badge-gray">Not Updated</span>';

      if (st.toLowerCase() === 'present') {
        statusClass = 'present';
        badgeHtml = '<span class="period-status-chip badge-green">✅ Present</span>';
      } else if (st.toLowerCase() === 'absent') {
        statusClass = 'absent';
        badgeHtml = '<span class="period-status-chip badge-red">❌ Absent</span>';
      } else if (st.toLowerCase() === 'permission') {
        statusClass = 'permission';
        badgeHtml = '<span class="period-status-chip badge-orange">📝 Permission</span>';
      }

      return `
        <div class="today-period-card ${statusClass}">
          <div class="period-top">
            <span class="period-time">⏰ ${cls.time || '00:00:00'}</span>
            ${badgeHtml}
          </div>
          <div class="period-subject">${escapeHtml(cls.subjectName || 'Subject')}</div>
          ${cls.facultyName ? `<div class="period-faculty">👤 ${escapeHtml(cls.facultyName)}</div>` : ''}
          ${cls.roomNo ? `<div class="period-room">📍 Room ${escapeHtml(cls.roomNo)}</div>` : ''}
        </div>
      `;
    }).join('');
  }

  renderQuickSubjects() {
    const container = document.getElementById('quick-subjects-grid');
    if (!container) return;

    const coreSubjects = this.state.attendance.slice(0, 4);
    container.innerHTML = coreSubjects.map(s => this.createSubjectCardHtml(s)).join('');
  }

  renderSubjects() {
    const container = document.getElementById('full-subjects-container');
    if (!container) return;

    if (!this.state.attendance || this.state.attendance.length === 0) {
      container.innerHTML = `<p style="color:var(--text-muted); text-align:center; padding:2rem;">No subjects found.</p>`;
      return;
    }

    container.innerHTML = this.state.attendance.map(s => this.createSubjectCardHtml(s)).join('');
  }

  createSubjectCardHtml(subject) {
    const pct = subject.percentage || 0;
    const isSafe = pct >= this.state.targetPercentage;
    const isWarning = pct >= 65 && !isSafe;
    const pctColor = isSafe ? 'var(--emerald)' : (isWarning ? 'var(--amber)' : 'var(--rose)');
    const barColor = isSafe ? 'var(--emerald)' : (isWarning ? 'var(--amber)' : 'var(--rose)');
    const predClass = isSafe ? 'prediction-green' : (isWarning ? 'prediction-orange' : 'prediction-red');

    let adviceIcon = isSafe ? '🛡️' : (isWarning ? '⚠️' : '🚨');
    let adviceText = '';

    if (subject.safeBunks > 0) {
      adviceText = `Safe to miss <strong>${subject.safeBunks}</strong> more class${subject.safeBunks !== 1 ? 'es' : ''}`;
    } else if (subject.classesNeeded > 0) {
      adviceText = `Must attend next <strong>${subject.classesNeeded}</strong> classes to hit ${Math.round(this.state.targetPercentage)}%`;
    } else {
      adviceText = `On the limit! Do not miss next lecture.`;
    }

    return `
      <div class="subject-card">
        <div class="subj-header">
          <div>
            <span class="subj-code">${escapeHtml(subject.code || 'CORE')}</span>
            <div class="subj-name">${escapeHtml(subject.subjectName || 'Course')}</div>
            ${subject.faculty ? `<span style="font-size:0.75rem; color:var(--text-dim); display:block; margin-top:0.2rem;">👨‍🏫 ${escapeHtml(subject.faculty)}</span>` : ''}
          </div>
          <div class="subj-pct" style="color: ${pctColor}">${pct}%</div>
        </div>

        <div>
          <div class="subj-counts">
            <span>Attended: <strong>${subject.attended}</strong></span>
            <span>Total Conducted: <strong>${subject.conducted}</strong></span>
          </div>

          <div class="progress-bar-wrap">
            <div class="progress-bar" style="width: ${Math.min(100, pct)}%; background: ${barColor}"></div>
            <div class="target-marker" style="left: ${this.state.targetPercentage}%" title="${this.state.targetPercentage}% Target"></div>
          </div>

          <div class="subj-prediction-box ${predClass}">
            <span>${adviceIcon}</span>
            <span>${adviceText}</span>
          </div>
        </div>
      </div>
    `;
  }

  renderSimulator() {
    const container = document.getElementById('simulator-rows-container');
    if (!container) return;

    container.innerHTML = this.state.attendance.map(s => {
      const sim = this.state.simulations[s.code] || { attend: 0, bunk: 0 };
      return `
        <div class="sim-row" data-code="${escapeHtml(s.code)}">
          <div class="sim-row-info">
            <div class="sim-row-name">${escapeHtml(s.subjectName)}</div>
            <div class="sim-row-stats">Current: ${s.attended}/${s.conducted} (${s.percentage}%)</div>
          </div>

          <div class="sim-controls">
            <div class="control-group">
              <span class="control-label" style="color: var(--emerald);">+ Attend:</span>
              <button class="counter-btn" onclick="app.adjustSimulation('${escapeHtml(s.code)}', 'attend', -1)">-</button>
              <span class="counter-val" id="sim-att-${escapeHtml(s.code)}">${sim.attend}</span>
              <button class="counter-btn" onclick="app.adjustSimulation('${escapeHtml(s.code)}', 'attend', 1)">+</button>
            </div>

            <div class="control-group">
              <span class="control-label" style="color: var(--rose);">+ Bunk:</span>
              <button class="counter-btn" onclick="app.adjustSimulation('${escapeHtml(s.code)}', 'bunk', -1)">-</button>
              <span class="counter-val" id="sim-bnk-${escapeHtml(s.code)}">${sim.bunk}</span>
              <button class="counter-btn" onclick="app.adjustSimulation('${escapeHtml(s.code)}', 'bunk', 1)">+</button>
            </div>

            <div class="sim-result-badge">
              <span class="sim-new-pct" id="sim-pct-${escapeHtml(s.code)}">${s.percentage}%</span>
              <span class="sim-diff" id="sim-diff-${escapeHtml(s.code)}">+0.0%</span>
            </div>
          </div>
        </div>
      `;
    }).join('');

    this.updateSimulatorCalculations();
  }

  adjustSimulation(code, type, delta) {
    if (!this.state.simulations[code]) {
      this.state.simulations[code] = { attend: 0, bunk: 0 };
    }
    const current = this.state.simulations[code][type];
    const newVal = Math.max(0, current + delta);
    this.state.simulations[code][type] = newVal;

    const valEl = document.getElementById(`sim-${type === 'attend' ? 'att' : 'bnk'}-${code}`);
    if (valEl) valEl.textContent = newVal;

    this.updateSimulatorCalculations();
  }

  resetSimulations() {
    this.state.simulations = {};
    if (this.state.attendance) {
      this.state.attendance.forEach(s => {
        this.state.simulations[s.code] = { attend: 0, bunk: 0 };
      });
    }
    const simPane = document.getElementById('tab-simulator');
    if (simPane && simPane.classList.contains('active')) {
      this.renderSimulator();
    } else {
      this.updateSimulatorCalculations();
    }
  }

  updateSimulatorCalculations() {
    if (!this.state.attendance || this.state.attendance.length === 0) return;

    let totAttOff = 0;
    let totCondOff = 0;
    let sumOffPct = 0;
    let countOff = 0;

    this.state.attendance.forEach(s => {
      const code = s.code;
      const sim = this.state.simulations[code] || { attend: 0, bunk: 0 };
      const newAtt = s.attended + sim.attend;
      const newCond = s.conducted + sim.attend + sim.bunk;
      const newPct = newCond > 0 ? round((newAtt / newCond) * 100, 2) : 0;
      const diff = round(newPct - s.percentage, 2);

      const pctEl = document.getElementById(`sim-pct-${code}`);
      const diffEl = document.getElementById(`sim-diff-${code}`);

      if (pctEl) {
        pctEl.textContent = `${newPct}%`;
        pctEl.style.color = newPct >= this.state.targetPercentage ? 'var(--emerald)' : (newPct >= 65 ? 'var(--amber)' : 'var(--rose)');
      }
      if (diffEl) {
        diffEl.textContent = `${diff >= 0 ? '+' : ''}${diff}%`;
        diffEl.style.color = diff >= 0 ? 'var(--emerald)' : 'var(--rose)';
      }

      const isTT = ['TECHNICALTRAINING', 'APTITUDE', 'SOFTSKILLS', 'TT'].includes(code.toUpperCase());
      if (!isTT) {
        totAttOff += newAtt;
        totCondOff += newCond;
        sumOffPct += newPct;
        countOff++;
      }
    });

    const projectedOffPct = countOff > 0 ? round(sumOffPct / countOff, 2) : 0;
    const currentOffPct = this.state.overallAttendance ? this.state.overallAttendance.percentage : 0;
    const netDelta = round(projectedOffPct - currentOffPct, 2);

    const currEl = document.getElementById('sim-current-pct');
    const projEl = document.getElementById('sim-projected-pct');
    const deltaEl = document.getElementById('sim-delta-pct');

    if (currEl) currEl.textContent = `${currentOffPct}%`;
    if (projEl) {
      projEl.textContent = `${projectedOffPct}%`;
      projEl.style.color = projectedOffPct >= this.state.targetPercentage ? 'var(--emerald)' : 'var(--rose)';
    }
    if (deltaEl) {
      deltaEl.textContent = `${netDelta >= 0 ? '+' : ''}${netDelta}%`;
      deltaEl.style.color = netDelta >= 0 ? 'var(--emerald)' : 'var(--rose)';
    }
  }

  renderTimetable() {
    const container = document.getElementById('timetable-schedule-container');
    if (!container) return;

    const tt = this.state.weeklyTimetable || {};
    const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
    const activeDay = this.state.selectedTimetableDay;

    const daysToRender = activeDay === 'All' ? days.filter(d => tt[d] && tt[d].length > 0) : [activeDay];

    if (daysToRender.length === 0 || !daysToRender.some(d => tt[d] && tt[d].length > 0)) {
      container.innerHTML = `
        <div style="padding: 3rem; text-align: center; color: var(--text-muted); background: var(--bg-secondary); border-radius: var(--radius-md);">
          <span style="font-size: 2rem; display: block; margin-bottom: 0.5rem;">📅</span>
          <strong>No classes scheduled for ${activeDay}.</strong>
        </div>
      `;
      return;
    }

    container.innerHTML = daysToRender.map(day => {
      const classes = tt[day] || [];
      if (classes.length === 0) return '';

      return `
        <div class="day-schedule-block">
          <h4>📌 ${day} (${classes.length} Periods)</h4>
          <div class="day-periods-grid">
            ${classes.map(c => `
              <div class="tt-period-card">
                <div class="tt-time">⏰ ${c.time || '00:00:00'}</div>
                <div class="tt-subject">${escapeHtml(c.subjectName)}</div>
                <div class="tt-meta">
                  ${c.code ? `<span class="subj-code" style="margin-right:0.4rem;">${escapeHtml(c.code)}</span>` : ''}
                  ${c.roomNo ? `<span>📍 ${escapeHtml(c.roomNo)}</span>` : ''}
                </div>
                ${c.facultyName ? `<div style="font-size:0.75rem; color:var(--text-dim); margin-top:0.35rem;">👤 ${escapeHtml(c.facultyName)}</div>` : ''}
              </div>
            `).join('')}
          </div>
        </div>
      `;
    }).join('');
  }

  toLocalDateStr(date) {
    const y = date.getFullYear();
    const m = String(date.getMonth() + 1).padStart(2, '0');
    const d = String(date.getDate()).padStart(2, '0');
    return `${y}-${m}-${d}`;
  }

  parseLocalDateStr(str) {
    if (!str || !/^\d{4}-\d{2}-\d{2}$/.test(str)) return null;
    const [y, m, d] = str.split('-').map(Number);
    return new Date(y, m - 1, d);
  }

  getWeekdayName(date) {
    return ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'][date.getDay()];
  }

  setLeaveMode(mode) {
    this.state.leaveMode = mode === 'range' ? 'range' : 'single';
    const singleBtn = document.getElementById('btn-leave-mode-single');
    const rangeBtn = document.getElementById('btn-leave-mode-range');
    const endWrap = document.getElementById('wrap-leave-end-date');
    const startLbl = document.getElementById('lbl-leave-start-date');

    if (singleBtn) singleBtn.classList.toggle('active', this.state.leaveMode === 'single');
    if (rangeBtn) rangeBtn.classList.toggle('active', this.state.leaveMode === 'range');
    if (endWrap) endWrap.classList.toggle('hidden', this.state.leaveMode === 'single');
    if (startLbl) startLbl.textContent = this.state.leaveMode === 'range' ? 'Start Date' : 'Leave Date';

    if (this.state.leaveMode === 'single') {
      this.state.leaveEndDate = this.state.leaveStartDate;
    } else if (!this.state.leaveEndDate || this.state.leaveEndDate <= this.state.leaveStartDate) {
      const start = this.parseLocalDateStr(this.state.leaveStartDate) || new Date();
      const plusTwo = new Date(start.getFullYear(), start.getMonth(), start.getDate() + 2);
      this.state.leaveEndDate = this.toLocalDateStr(plusTwo);
    }

    const endInput = document.getElementById('leave-end-date');
    if (endInput && this.state.leaveEndDate) endInput.value = this.state.leaveEndDate;
    this.state.leaveAttendOverrides = {};
    this.renderLeavePlanner();
  }

  applyQuickLeaveSelection(choice) {
    const now = new Date();
    const base = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    let targetDate = base;

    if (choice === 'tomorrow') {
      targetDate = new Date(base.getFullYear(), base.getMonth(), base.getDate() + 1);
    } else if (choice !== 'today') {
      const dayNames = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
      const wantIdx = dayNames.indexOf(choice);
      if (wantIdx !== -1) {
        let diff = (wantIdx - base.getDay() + 7) % 7;
        if (diff === 0) diff = 7;
        targetDate = new Date(base.getFullYear(), base.getMonth(), base.getDate() + diff);
      }
    }

    const dateStr = this.toLocalDateStr(targetDate);
    this.state.leaveStartDate = dateStr;
    this.state.leaveEndDate = dateStr;
    this.state.leaveAttendOverrides = {};

    const startInput = document.getElementById('leave-start-date');
    const endInput = document.getElementById('leave-end-date');
    if (startInput) startInput.value = dateStr;
    if (endInput) endInput.value = dateStr;

    if (this.state.leaveMode === 'range') {
      this.setLeaveMode('single');
    }

    document.querySelectorAll('[data-quick-leave]').forEach(p => {
      p.classList.toggle('active', p.getAttribute('data-quick-leave') === choice);
    });
    this.renderLeavePlanner();
  }

  matchAttendanceSubject(cls) {
    const list = this.state.attendance || [];
    if (!list.length || !cls) return null;

    const codeNorm = String(cls.code || '').trim().toUpperCase();
    const nameNorm = String(cls.subjectName || '').trim().toUpperCase().replace(/\s+/g, ' ');

    if (codeNorm) {
      const byCode = list.find(s => String(s.code || '').trim().toUpperCase() === codeNorm);
      if (byCode) return byCode;
    }

    if (nameNorm) {
      const byName = list.find(s => String(s.subjectName || '').trim().toUpperCase().replace(/\s+/g, ' ') === nameNorm);
      if (byName) return byName;

      const strip = str => str.replace(/[^A-Z0-9]/g, '');
      const cleanName = strip(nameNorm);
      if (cleanName) {
        const byFuzzy = list.find(s => {
          const cand = strip(String(s.subjectName || '').toUpperCase());
          return cand && (cand === cleanName || cand.includes(cleanName) || cleanName.includes(cand));
        });
        if (byFuzzy) return byFuzzy;
      }
    }
    return null;
  }

  toggleLeavePeriod(periodKey) {
    this.state.leaveAttendOverrides[periodKey] = !this.state.leaveAttendOverrides[periodKey];
    this.renderLeavePlanner();
  }

  computeLeaveProjection(dayEntries, useOverrides = true) {
    const missedByKey = {};
    const periodRows = [];
    const target = this.state.targetPercentage || 75;

    dayEntries.forEach(entry => {
      (entry.classes || []).forEach((cls, idx) => {
        const periodKey = `${entry.dateStr}|${idx}`;
        const willAttend = useOverrides ? !!this.state.leaveAttendOverrides[periodKey] : false;
        const matched = this.matchAttendanceSubject(cls);
        const subjKey = matched ? (matched.code || matched.subjectName) : null;

        if (subjKey && !willAttend) {
          missedByKey[subjKey] = (missedByKey[subjKey] || 0) + 1;
        }
        periodRows.push({
          ...entry,
          cls,
          periodKey,
          willAttend,
          matched,
          subjKey
        });
      });
    });

    const isTTCode = code => ['TECHNICALTRAINING', 'APTITUDE', 'SOFTSKILLS', 'TT'].includes(String(code || '').toUpperCase());

    const projectedByKey = {};
    let sumOffPct = 0;
    let countOff = 0;

    (this.state.attendance || []).forEach(s => {
      const key = s.code || s.subjectName;
      const missed = missedByKey[key] || 0;
      const newAtt = s.attended;
      const newCond = s.conducted + missed;
      const insights = this.calculateSubjectInsights(newAtt, newCond, target);
      const deltaPct = round(insights.percentage - s.percentage, 2);

      projectedByKey[key] = {
        ...s,
        missed,
        newAtt,
        newCond,
        newPct: insights.percentage,
        deltaPct,
        newSafeBunks: insights.safeBunks,
        newClassesNeeded: insights.classesNeeded
      };

      if (!isTTCode(s.code)) {
        sumOffPct += insights.percentage;
        countOff++;
      }
    });

    const currentOffPct = this.state.overallAttendance ? this.state.overallAttendance.percentage : 0;
    const projectedOffPct = countOff > 0 ? round(sumOffPct / countOff, 2) : currentOffPct;
    const netOffDelta = round(projectedOffPct - currentOffPct, 2);

    const skippedPeriods = periodRows.filter(r => !r.willAttend);
    const unsafeSubjectKeys = new Set();
    const safeSkipPeriods = [];
    const mustAttendPeriods = [];

    periodRows.forEach(row => {
      if (!row.subjKey || !projectedByKey[row.subjKey]) return;
      const proj = projectedByKey[row.subjKey];
      const belowTarget = proj.newPct < target;
      row.proj = proj;

      if (!row.willAttend) {
        if (belowTarget) {
          unsafeSubjectKeys.add(row.subjKey);
          mustAttendPeriods.push(row);
        } else {
          safeSkipPeriods.push(row);
        }
      }
    });

    return {
      periodRows,
      projectedByKey,
      currentOffPct,
      projectedOffPct,
      netOffDelta,
      totalScheduled: periodRows.length,
      totalSkipped: skippedPeriods.length,
      unsafeCount: unsafeSubjectKeys.size,
      safeSkipCount: safeSkipPeriods.length,
      mustAttendCount: mustAttendPeriods.length
    };
  }

  renderLeavePlanner() {
    const verdictEl = document.getElementById('leave-verdict-banner');
    const periodsEl = document.getElementById('leave-periods-container');
    const rankEl = document.getElementById('leave-week-rank-grid');
    if (!verdictEl || !periodsEl || !rankEl) return;

    if (!this.state.leaveStartDate) {
      const now = new Date();
      const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
      const tStr = this.toLocalDateStr(tomorrow);
      this.state.leaveStartDate = tStr;
      this.state.leaveEndDate = tStr;
    }

    const startInput = document.getElementById('leave-start-date');
    const endInput = document.getElementById('leave-end-date');
    if (startInput && startInput.value !== this.state.leaveStartDate) startInput.value = this.state.leaveStartDate;
    if (endInput && endInput.value !== this.state.leaveEndDate) endInput.value = this.state.leaveEndDate || this.state.leaveStartDate;

    const tt = this.state.weeklyTimetable || {};
    const target = this.state.targetPercentage || 75;

    const startDt = this.parseLocalDateStr(this.state.leaveStartDate) || new Date();
    let endDt = this.state.leaveMode === 'range'
      ? (this.parseLocalDateStr(this.state.leaveEndDate) || startDt)
      : startDt;
    if (endDt < startDt) endDt = startDt;

    const dayEntries = [];
    const maxDays = 14;
    for (let i = 0; i < maxDays; i++) {
      const cur = new Date(startDt.getFullYear(), startDt.getMonth(), startDt.getDate() + i);
      if (cur > endDt) break;
      const dStr = this.toLocalDateStr(cur);
      const weekday = this.getWeekdayName(cur);
      const classes = tt[weekday] || [];
      dayEntries.push({
        dateStr: dStr,
        dateLabel: cur.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' }),
        weekday,
        classes
      });
    }

    const proj = this.computeLeaveProjection(dayEntries, true);

    if (proj.totalScheduled === 0) {
      verdictEl.className = 'leave-verdict-card verdict-safe';
      verdictEl.innerHTML = `
        <div class="verdict-main">
          <div class="verdict-title">🎉 No Classes Scheduled — 100% Free Day!</div>
          <div class="verdict-sub">Your timetable shows 0 periods for the selected date${dayEntries.length > 1 ? 's' : ''}. Your attendance stays untouched at ${proj.currentOffPct}%.</div>
        </div>
        <div class="verdict-metrics">
          <div class="verdict-stat">
            <span class="verdict-stat-lbl">Official %</span>
            <span class="verdict-stat-val" style="color:var(--emerald)">${proj.currentOffPct}%</span>
          </div>
        </div>
      `;
      periodsEl.innerHTML = `
        <div style="padding: 1.5rem; text-align: center; color: var(--text-muted); background: var(--bg-secondary); border-radius: var(--radius-md); border: 1px solid var(--border-color);">
          No periods scheduled on ${dayEntries.map(d => escapeHtml(d.dateLabel)).join(', ')}.
        </div>
      `;
    } else {
      let vClass = 'verdict-safe';
      let vTitle = '✅ Safe to Take Full Leave!';
      let vSub = `All scheduled subjects stay ≥${Math.round(target)}% even if you skip all ${proj.totalSkipped} period${proj.totalSkipped !== 1 ? 's' : ''}.`;

      if (proj.totalSkipped === 0) {
        vClass = 'verdict-safe';
        vTitle = '📚 Attending All Scheduled Periods';
        vSub = 'Every period is currently marked Attend. Click any period below to test skipping it.';
      } else if (proj.unsafeCount > 0 && proj.safeSkipCount > 0) {
        vClass = 'verdict-partial';
        vTitle = `⚠️ Partial Bunk Recommended (${proj.unsafeCount} Subject${proj.unsafeCount !== 1 ? 's' : ''} at Risk)`;
        vSub = `${proj.safeSkipCount} period${proj.safeSkipCount !== 1 ? 's are' : ' is'} safe to skip, but ${proj.mustAttendCount} period${proj.mustAttendCount !== 1 ? 's' : ''} will drop below ${Math.round(target)}%. Toggle risky ones to "Attend" below!`;
      } else if (proj.unsafeCount > 0) {
        vClass = 'verdict-danger';
        vTitle = '🚨 High Risk — Avoid Skipping Full Day';
        vSub = `${proj.unsafeCount} scheduled subject${proj.unsafeCount !== 1 ? 's' : ''} would fall below ${Math.round(target)}%.`;
      }

      const projColor = proj.projectedOffPct >= target ? 'var(--emerald)' : (proj.projectedOffPct >= 65 ? 'var(--amber)' : 'var(--rose)');
      const deltaColor = proj.netOffDelta >= 0 ? 'var(--emerald)' : 'var(--rose)';

      verdictEl.className = `leave-verdict-card ${vClass}`;
      verdictEl.innerHTML = `
        <div class="verdict-main">
          <div class="verdict-title">${vTitle}</div>
          <div class="verdict-sub">${vSub}</div>
        </div>
        <div class="verdict-metrics">
          <div class="verdict-stat">
            <span class="verdict-stat-lbl">Core % Shift</span>
            <span class="verdict-stat-val" style="color:${projColor}">${proj.currentOffPct}% &rarr; ${proj.projectedOffPct}%</span>
          </div>
          <div class="verdict-stat">
            <span class="verdict-stat-lbl">Net Impact</span>
            <span class="verdict-stat-val" style="color:${deltaColor}">${proj.netOffDelta >= 0 ? '+' : ''}${proj.netOffDelta}%</span>
          </div>
          <div class="verdict-stat">
            <span class="verdict-stat-lbl">Skipping</span>
            <span class="verdict-stat-val">${proj.totalSkipped}/${proj.totalScheduled}</span>
          </div>
        </div>
      `;

      const showGroupHeaders = dayEntries.length > 1;
      const chunks = [];
      dayEntries.forEach(entry => {
        if (!entry.classes.length) return;
        if (showGroupHeaders) {
          chunks.push(`<div class="leave-day-group-title">📌 ${escapeHtml(entry.dateLabel)} (${entry.classes.length} Periods)</div>`);
        }
        entry.classes.forEach((cls, idx) => {
          const row = proj.periodRows.find(r => r.dateStr === entry.dateStr && r.cls === cls && r.periodKey === `${entry.dateStr}|${idx}`);
          const p = row && row.proj ? row.proj : null;
          let statusClass = 'status-safe';
          let chipHtml = '<span class="period-status-chip badge-gray">ℹ️ Not Tracked in GEMS</span>';
          let shiftHtml = '<span style="color:var(--text-muted)">No attendance record</span>';

          if (row && row.willAttend && p) {
            statusClass = 'is-attending';
            chipHtml = '<span class="period-status-chip badge-gray">📘 Attending</span>';
            shiftHtml = `<span>${p.percentage}% (No loss)</span>`;
          } else if (p) {
            const isSafe = p.newPct >= target;
            const isWarn = !isSafe && p.newPct >= 65;
            statusClass = isSafe ? 'status-safe' : (isWarn ? 'status-caution' : 'status-danger');
            chipHtml = isSafe
              ? `<span class="period-status-chip badge-green">🟢 Safe to Skip (${p.newSafeBunks} left)</span>`
              : `<span class="period-status-chip ${isWarn ? 'badge-orange' : 'badge-red'}">${isWarn ? '🟡 Drops Below ' + Math.round(target) + '%' : '🔴 Critical (+' + p.newClassesNeeded + ' needed)'}</span>`;
            const pctColor = isSafe ? 'var(--emerald)' : (isWarn ? 'var(--amber)' : 'var(--rose)');
            shiftHtml = `
              <div>${p.percentage}% &rarr; <strong style="color:${pctColor}">${p.newPct}%</strong></div>
              <div style="font-size:0.74rem;color:var(--rose)">${p.deltaPct}% (${p.newAtt}/${p.newCond})</div>
            `;
          }

          const toggleCls = row && row.willAttend ? 'attend-active' : 'skip-active';
          const toggleText = row && row.willAttend ? '✅ Attending' : '🚫 Skipping';

          chunks.push(`
            <div class="leave-period-card ${statusClass}">
              <div class="leave-period-info">
                <div class="leave-period-meta">
                  <span class="period-time">⏰ ${escapeHtml(cls.time || '00:00:00')}</span>
                  ${cls.roomNo ? `<span>📍 ${escapeHtml(cls.roomNo)}</span>` : ''}
                  ${cls.facultyName ? `<span>👤 ${escapeHtml(cls.facultyName)}</span>` : ''}
                </div>
                <div class="leave-period-name">${escapeHtml(cls.subjectName || 'Subject')}</div>
              </div>
              <div class="leave-period-impact">
                ${chipHtml}
                <div class="leave-pct-shift">${shiftHtml}</div>
                <button type="button" class="leave-toggle-btn ${toggleCls}" onclick="app.toggleLeavePeriod('${escapeHtml(`${entry.dateStr}|${idx}`)}')">${toggleText}</button>
              </div>
            </div>
          `);
        });
      });
      periodsEl.innerHTML = chunks.join('');
    }

    // Weekly Best Day to Bunk Ranking
    const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
    const rankings = weekdays
      .filter(d => Array.isArray(tt[d]) && tt[d].length > 0)
      .map(day => {
        const res = this.computeLeaveProjection([{ dateStr: day, dateLabel: day, weekday: day, classes: tt[day] }], false);
        return { day, ...res };
      })
      .sort((a, b) => (a.unsafeCount - b.unsafeCount) || (b.netOffDelta - a.netOffDelta) || (a.totalScheduled - b.totalScheduled));

    if (!rankings.length) {
      rankEl.innerHTML = `<p style="color:var(--text-muted);">No weekly timetable entries available to rank.</p>`;
      return;
    }

    rankEl.innerHTML = rankings.map((r, idx) => {
      const isBest = idx === 0;
      const badge = r.unsafeCount === 0
        ? `<span class="period-status-chip badge-green">All ≥${Math.round(target)}%</span>`
        : `<span class="period-status-chip badge-red">${r.unsafeCount} at risk</span>`;
      return `
        <button type="button" class="rank-day-card ${isBest ? 'rank-best' : ''}" onclick="app.applyQuickLeaveSelection('${r.day}')">
          <div class="rank-day-top">
            <span class="rank-day-name">${isBest ? '🏆 ' : ''}${r.day}</span>
            ${badge}
          </div>
          <div class="rank-day-stats">
            <span>Periods scheduled: <strong>${r.totalScheduled}</strong></span>
            <span>Core impact: <strong style="color:${r.unsafeCount === 0 ? 'var(--emerald)' : 'var(--rose)'}">${r.netOffDelta >= 0 ? '+' : ''}${r.netOffDelta}%</strong> (${r.projectedOffPct}%)</span>
          </div>
        </button>
      `;
    }).join('');
  }

  renderReport() {
    const container = document.getElementById('printable-report');
    if (!container) return;

    const student = this.state.student || {};
    const off = this.state.overallAttendance || { percentage: 0, attended: 0, conducted: 0 };
    const dateStr = new Date().toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' });

    container.innerHTML = `
      <div class="report-header">
        <div>
          <h2 style="font-size: 1.4rem; font-weight: 800; margin-bottom: 0.25rem;">MADANAPALLE INSTITUTE OF TECHNOLOGY & SCIENCE</h2>
          <p style="font-size: 0.85rem; color: var(--text-muted);">GEMS IMS - Official Cumulative Student Attendance Statement</p>
        </div>
        <div style="text-align: right; font-size: 0.8rem; color: var(--text-muted);">
          <div><strong>Date:</strong> ${dateStr}</div>
          <div><strong>Status:</strong> Active Enrolled</div>
        </div>
      </div>

      <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; background: var(--bg-card); padding: 1rem; border-radius: var(--radius-sm);">
        <div><span style="color:var(--text-dim); font-size:0.75rem;">STUDENT NAME</span><br><strong>${escapeHtml(student.name || 'Student')}</strong></div>
        <div><span style="color:var(--text-dim); font-size:0.75rem;">ROLL / USN</span><br><strong>${escapeHtml(student.usn || student.id || '')}</strong></div>
        <div><span style="color:var(--text-dim); font-size:0.75rem;">ACADEMIC CORE ATTENDANCE</span><br><strong style="font-size:1.1rem; color: ${off.percentage >= this.state.targetPercentage ? 'var(--emerald)' : 'var(--rose)'};">${off.percentage}%</strong></div>
      </div>

      <table class="report-table">
        <thead>
          <tr>
            <th>Course Code</th>
            <th>Course Title</th>
            <th style="text-align: center;">Attended</th>
            <th style="text-align: center;">Conducted</th>
            <th style="text-align: center;">Percentage</th>
            <th>Target Advice (${Math.round(this.state.targetPercentage)}%)</th>
          </tr>
        </thead>
        <tbody>
          ${this.state.attendance.map(s => `
            <tr>
              <td><code>${escapeHtml(s.code || '')}</code></td>
              <td><strong>${escapeHtml(s.subjectName)}</strong></td>
              <td style="text-align: center;">${s.attended}</td>
              <td style="text-align: center;">${s.conducted}</td>
              <td style="text-align: center; font-weight: bold; color: ${s.percentage >= this.state.targetPercentage ? 'var(--emerald)' : 'var(--rose)'};">${s.percentage}%</td>
              <td>${escapeHtml(s.message)}</td>
            </tr>
          `).join('')}
        </tbody>
        <tfoot>
          <tr style="font-weight: bold; background: var(--bg-card);">
            <td colspan="2">Official Core Academic Total</td>
            <td style="text-align: center;">${off.attended}</td>
            <td style="text-align: center;">${off.conducted}</td>
            <td style="text-align: center; color: var(--emerald);">${off.percentage}%</td>
            <td>${off.percentage >= this.state.targetPercentage ? '✅ Eligible for Semester Exams' : '⚠️ Attendance Shortage Warning'}</td>
          </tr>
        </tfoot>
      </table>
    `;
  }

  exportJSON() {
    const studentData = this.state.student ? { ...this.state.student } : null;
    if (studentData) {
      delete studentData.department;
      delete studentData.branch;
      delete studentData.year;
    }

    const dataToExport = {
      app: 'MITS CAMPUS WEB',
      student: studentData,
      overallAttendance: this.state.overallAttendance,
      attendance: this.state.attendance,
      todaysClasses: this.state.todaysClasses,
      weeklyTimetable: this.state.weeklyTimetable,
      targetPercentage: this.state.targetPercentage,
      exportedAt: new Date().toISOString()
    };

    const blob = new Blob([JSON.stringify(dataToExport, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `MITSCampusWeb_Attendance_${this.state.student ? (this.state.student.usn || this.state.student.id) : 'export'}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function round(val, decimals = 2) {
  const factor = Math.pow(10, decimals);
  return Math.round(val * factor) / factor;
}

function jsonParseSafe(str) {
  try {
    return JSON.parse(str);
  } catch (e) {
    return null;
  }
}

const app = new WebCampusApp();

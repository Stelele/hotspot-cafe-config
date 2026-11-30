/* Njeremoto hook for the STOCK RADIUSDesk bootstrap5 login page.
 *
 * DEPLOY: scp to /var/www/rdcore/login/bootstrap5/js/njeremoto.js on the droplet
 * (UNTRACKED by rdcore git -> survives upstream pulls), plus ONE script-tag line
 * in login/bootstrap5/index.html after the sDynamic.js include:
 *     <script src="js/njeremoto.js"></script>
 * If an upstream update ever drops that line, re-adding it is the only maintenance.
 *
 * What it does (additive only -- never modifies engine behavior):
 *  1. Brand: bird logo next to the navbar title (engine sets the text; we prepend once).
 *  2. Buy button injected into the #nav-voucher pane -> Frappe checkout, with
 *     linklogin = this page URL so the portal returns #rd-voucher= here.
 *  2b. Fair-use notice under the Buy button (no torrents / piracy; router enforces it).
 *  3. #rd-voucher= fragment receiver (ported from the old router login.html):
 *     fills #txtVoucher, clicks #btnConnect, sessionStorage stash + 2 retries +
 *     manual-code banner. Plus the dormant postMessage listener for iframe mode.
 *  4. Welcome back: phones auto-login after buying and the captive-portal
 *     window closes before they see the code. The Buy link carries this
 *     device's MAC (router passes mac= to this page) so the sale records it;
 *     next time the device lands here, ask ERPNext for its recent voucher and
 *     show it with a one-tap Connect. Needs radius_desk with
 *     get_welcome_back_voucher (it sends the CORS header for this origin).
 *  5. TEMPORARY welcome-back tracker (added 2026-11-30, remove once the
 *     feature is proven on real phones): each step requests img/rd-wb.gif on
 *     this droplet so nginx's access log records it with the browser.
 *     droplet/welcome-back-report.sh matches the log against RADIUS logins.
 *     Sends only the event and the device MAC (already in this page's URL);
 *     never the voucher code.
 */
(function () {
    'use strict';

    var BIRD_SVG = '<svg version="1.1" xmlns="http://www.w3.org/2000/svg" width="44" height="44" style="vertical-align:middle;margin-right:8px"> <path d="M0 0 C3.25492831 3.12139278 5.93828694 6.19156634 8.4375 9.9375 C18.34375299 23.66657418 31.21890341 33.47898223 44.78564453 43.36669922 C49.34343606 46.72851017 53.69678698 50.31859773 58 54 C58.85722656 54.72316406 59.71445313 55.44632813 60.59765625 56.19140625 C71.20504681 65.3908777 77.78131374 75.5957056 84 88 C86.52686729 86.73656636 86.6193416 85.90343468 87.62890625 83.31640625 C96.05397626 62.58725568 96.05397626 62.58725568 105.375 57.7734375 C111.61107698 55.93602196 119.28315027 55.81760399 125.3125 58.4375 C132.20524926 62.54102233 136.49795616 68.99591232 140 76 C141.89726889 77.86277309 143.87093469 79.39137288 146 81 C147.32 78.03 148.64 75.06 150 72 C149.05125 71.278125 148.1025 70.55625 147.125 69.8125 C144.29098473 67.47743108 143.17157 65.51471 142 62 C141.34 61.67 140.68 61.34 140 61 C137.8478425 52.71020815 137.36886035 45.79576427 141 38 C141.33 37.01 141.66 36.02 142 35 C146.92567982 35.69422333 149.07800533 38.90599326 152.1640625 42.53125 C156.39678557 48.22291166 157.38022201 54.05848649 158 61 C158.185625 60.0409375 158.185625 60.0409375 158.375 59.0625 C158.58125 58.051875 158.7875 57.04125 159 56 C159.11085937 55.32195312 159.22171875 54.64390625 159.3359375 53.9453125 C161.11314453 44.25450435 166.03006922 37.71657274 174 32 C177.31600072 30.14093001 180.13545058 29 184 29 C184.48942155 39.11471199 182.65412922 47.10236803 176.1015625 55.03515625 C173.14358491 57.80070036 169.91986285 59.26195254 166.2421875 60.8828125 C163.26850971 62.36447077 161.70757592 64.17878762 160 67 C159.67 67.99 159.34 68.98 159 70 C159.49628906 69.66226563 159.99257812 69.32453125 160.50390625 68.9765625 C168.87041798 63.48355859 175.17526045 62.68529706 185 64 C186 67 186 67 185.1015625 69.05078125 C180.74540532 75.72330772 175.66393071 80.44535643 168 83 C165.83876476 83.2757246 163.67060732 83.49928292 161.5 83.6875 C159.78296875 83.84798828 159.78296875 83.84798828 158.03125 84.01171875 C155 84 155 84 152 82 C149.98709647 90.30566989 149.43108503 98.49174287 149 107 C146.69 107 144.38 107 142 107 C140.67324383 102.47497068 141.42750801 98.67874099 142.4375 94.1875 C142.58509766 93.49462891 142.73269531 92.80175781 142.88476562 92.08789062 C143.24775612 90.39003185 143.6226822388.69473237 144 87 C138.74895654 86.89423254 135.39478998 86.90367069 131 90 C127.97029726 95.58330934 127.58478436 100.29026123 127.5 106.5625 C126.971304 122.03926039 124.43660525 136.56339475 113 148 C99.20769231 159 99.20769231 159 94 159 C93.67 159.66 93.34 160.32 93 161 C88.01403287 162.9587728 83.01338874 164.24071705 77.79418945 165.38305664 C68.27156967 167.48217915 57.4541116 170.05647803 51 178 C46.31779697 185.54674493 43.75091145 193.33759597 42 202 C35.55737751 201.53144564 30.78716783 199.78356171 25 197 C23.33805262 196.32165413 21.67401097 195.64800425 20 195 C20 194.34 20 193.68 20 193 C18.93652344 192.62101562 18.93652344 192.62101562 17.8515625 192.234375 C6.35945988 187.2597114 -0.88900328 177.8406116 -8 168 C-7 166 -7 166 -5.30444336 165.34912109 C-4.57362549 165.15914551 -3.84280762 164.96916992 -3.08984375 164.7734375 C-2.27233643 164.55042969 -1.4548291 164.32742187 -0.61254883 164.09765625 C0.27021729 163.85917969 1.1529834 163.62070313 2.0625 163.375 C15.17032531 159.6396276 26.95504644 154.05277523 38 146 C38.91523437 145.34902344 39.83046875 144.69804687 40.7734375 144.02734375 C49.45391825 138.52729848 49.45391825 138.52729848 56 131 C54.845 131 53.69 131 52.5 131 C45.26845797 130.25151237 39.06723874 126.25281726 32.75854492 122.89038086 C30.85194506 121.89051651 30.85194506 121.89051651 28.16015625 120.8828125 C25.03475874 119.60552527 23.32644596 117.43465274 21 115 C19.69171901 113.91157536 18.37887244 112.82862457 17.0625 111.75 C13.36993206 108.57299815 10.8527434 105.1597972 8.32421875 101.015625 C7.09864925 98.98033788 7.09864925 98.98033788 5.45703125 97.546875 C3.575472 95.54929467 2.92536428 93.57088653 2 91 C1.68160156 90.2678125 1.36320312 89.535625 1.03515625 88.78125 C-2.47196681 80.55570836 -5.06274446 71.9881445 -5 63 C-5.33 62.34 -5.66 61.68 -6 61 C-5.72057545 59.32345271 -5.39171753 57.65391846 -5 56 C-1.78562239 57.36098116 -0.28383645 58.66411336 1.625 61.5625 C5.68971839 67.23855177 11.25519691 73.7517323 18 76 C17.278125 75.46375 16.55625 74.9275 15.8125 74.375 C12.7239711 71.76690893 10.44494919 69.21336179 8 66 C8 65.34 8 64.68 8 64 C7.34 64 6.68 64 6 64 C4.7199797 61.37915083 3.4510063 58.75380121 2.1875 56.125 C1.83107422 55.39796875 1.47464844 54.6709375 1.10742188 53.921875 C-3.25312395 44.80073328 -5.56497592 36.45776777 -5.5 26.3125 C-5.49935547 25.36294434 -5.49871094 24.41338867 -5.49804688 23.43505859 C-5.31948566 14.90588063 -3.403372287.80344644 0 0 Z M98.796875 70.27734375 C96.09178612 74.37614147 94.27180071 78.80040259 92.48461914 83.36401367 C90.88043264 87.3834378 89.32224949 90.19164967 86 93 C85.505 92.01 85.505 92.01 85 91 C85.19916016 91.85658203 85.19916016 91.85658203 85.40234375 92.73046875 C87.70332169 103.29481274 89.75689603 113.88243239 85 124 C80.19696857 131.19336898 73.661088 134.91610807 66.1875 138.9375 C52.25764858 146.46502773 40.86978484 154.96844453 35.625 170.375 C33.3716734 178.40247603 32.61834856 186.17993106 36 194 C37.38963243 191.29387368 38.59632763 188.5633414 39.75 185.75 C45.15372575 173.69553487 53.93303536 167.69082006 66 163 C69.57410261 161.89577287 73.18570075 160.97621749 76.8125 160.0625 C88.59858119 156.94706777 100.12873077 153.89115996 109 145 C110.23491623 142.89282693 110.23491623 142.89282693 111 141 C111.66 141 112.32 141 113 141 C113.495 139.02 113.495 139.02 114 137 C114.66 137 115.32 137 116 137 C120.89886382 126.29859845 123.12742602 117.7384163 122.875 105.9375 C122.81407872 97.86107862 124.76268514 92.86041453 129 86 C129 85.34 129 84.68 129 84 C129.66 84 130.32 84 131 84 C131 83.34 131 82.68 131 82 C132.65 81.34 134.3 80.68 136 80 C132.8608043 73.11791711 129.52019705 67.48013883 123.25 63.0625 C113.27841184 59.80255772 105.47187983 62.376619 98.796875 70.27734375 Z " fill="#1EBAB9" transform="translate(69,48)"/> <path d="M0 0 C0.48942155 10.11471199 -1.34587078 18.10236803 -7.8984375 26.03515625 C-10.85641509 28.80070036 -14.08013715 30.26195254 -17.7578125 31.8828125 C-20.73149029 33.36447077 -22.29242408 35.17878762 -24 38 C-24.33 38.99 -24.66 39.98 -25 41 C-24.50371094 40.66226563 -24.00742188 40.32453125 -23.49609375 39.9765625 C-15.12958202 34.48355859 -8.82473955 33.68529706 1 35 C2 38 2 38 1.1015625 40.05078125 C-3.25459468 46.72330772 -8.33606929 51.44535643 -16 54 C-18.16123524 54.2757246 -20.32939268 54.49928292 -22.5 54.6875 C-23.6446875 54.79449219 -24.789375 54.90148437 -25.96875 55.01171875 C-29 55 -29 55 -32 53 C-34.01290353 61.30566989 -34.56891497 69.49174287 -35 78 C-37.31 78 -39.62 78 -42 78 C-43.32675617 73.47497068 -42.57249199 69.67874099 -41.5625 65.1875 C-41.41490234 64.49462891 -41.26730469 63.80175781 -41.11523438 63.08789062 C-40.75224388 61.39003185 -40.37731777 59.69473237 -40 58 C-39.34 58 -38.68 58 -38 58 C-37.87882813 57.41992188 -37.75765625 56.83984375 -37.6328125 56.2421875 C-36.66264526 51.71971558 -35.56602217 47.36249034 -34 43 C-34.9487542.278125 -35.8975 41.55625 -36.875 40.8125 C-39.70901527 38.47743108 -40.82843 36.51471 -42 33 C-42.66 32.67 -43.32 32.34 -44 32 C-46.1521575 23.71020815 -46.63113965 16.79576427 -43 9 C-42.67 8.01 -42.34 7.02 -42 6 C-37.07432018 6.69422333 -34.92199467 9.90599326 -31.8359375 13.53125 C-27.60321443 19.22291166 -26.61977799 25.05848649 -26 32 C-25.87625 31.360625 -25.7525 30.72125 -25.625 30.0625 C-25.315625 28.5465625 -25.315625 28.5465625 -25 27 C-24.83371094 25.98292969 -24.83371094 25.98292969 -24.6640625 24.9453125 C-22.88685547 15.25450435 -17.96993078 8.71657274 -10 3 C-6.68399928 1.14093001 -3.86454942 0 0 0 Z " fill="#97CC22" transform="translate(253,77)"/> <path d="M0 0 C2.475 0.99 2.475 0.99 5 2 C5.125 4.375 5.125 4.375 5 7 C3 9 3 9 0.375 9.125 C-0.40875 9.08375 -1.1925 9.0425 -2 9 C-2.66 7.35 -3.32 5.7 -4 4 C-2.68 2.68 -1.36 1.36 0 0 Z " fill="#21B5B8" transform="translate(190,117)"/> <path d="M0 0 C-1.65 0.66 -3.3 1.32 -5 2 C-4.649375 2.598125 -4.29875 3.19625 -3.9375 3.8125 C-3 6 -3 6 -4 9 C-6.475 5.04 -6.475 5.04 -9 1 C-5.57367167 -0.61798838 -3.61944899 -1.34053666 0 0 Z " fill="#27B6B1" transform="translate(70,214)"/> <path d="M0 0 C2.62187494 1.04874998 3.79371361 1.64931313 5.25 4.125 C5.4975 4.74375 5.745 5.3625 6 6 C5.01 5.67 4.02 5.34 3 5 C3 4.34 3 3.68 3 3 C2.34 3 1.68 3 1 3 C0.67 4.32 0.34 5.64 0 7 C-1.33332095 4.3333581 -0.67102033 2.83319697 0 0 Z " fill="#40BAA5" transform="translate(64,104)"/> <path d="" fill="#6BC1A0" transform="translate(0,0)"/> </svg>';
    var ERP = 'https://njeremoto.jh.erpnext.com';
    var PORTAL = ERP + '/voucher-checkout/?embed=1';
    var WELCOME_API = ERP + '/api/method/radius_desk.radius_desk.doctype.voucher_sale.voucher_sale.get_welcome_back_voucher';
    var MAC_RE = /^[0-9A-Fa-f]{2}([:-]?[0-9A-Fa-f]{2}){5}$/;
    var CODE_RE = /^[A-Za-z0-9_-]+$/;
    var MAX_RETRIES = 2;
    var TEAL = '#1EBAB9';

    function qs(name) {
        var m = new RegExp('[?&]' + name + '=([^&#]*)').exec(window.location.search || '');
        return m ? decodeURIComponent(m[1].replace(/\+/g, ' ')) : '';
    }

    function deviceMac() {
        var m = (qs('mac') || '').trim();
        return MAC_RE.test(m) ? m : '';
    }

    /* ---------- 1. Brand: bird next to navbar title ---------- */
    var branded = false;
    var brandTimer = setInterval(function () {
        if (branded) { clearInterval(brandTimer); return; }
        var t = document.getElementById('aTitle');
        if (t && t.textContent && t.textContent.trim() !== '') {
            var img = document.createElement('span');
            img.innerHTML = BIRD_SVG;
            t.insertBefore(img.firstChild, t.firstChild);
            t.style.marginLeft = '4px';
            branded = true;
            clearInterval(brandTimer);
        }
    }, 400);

    /* ---------- 2. Buy button in the voucher pane ---------- */
    var buyInjected = false;
    var buyTimer = setInterval(function () {
        if (buyInjected) { clearInterval(buyTimer); return; }
        var pane = document.getElementById('nav-voucher');
        if (!pane || !document.getElementById('txtVoucher')) return;
        buyInjected = true;
        clearInterval(buyTimer);

        var thisUrl = window.location.href.split('#')[0];
        var linkorig = qs('link_orig') || qs('linkorig');
        var mac = deviceMac();
        var href = PORTAL + '&linklogin=' + encodeURIComponent(thisUrl) +
            (linkorig ? '&linkorig=' + encodeURIComponent(linkorig) : '') +
            (mac ? '&mac=' + encodeURIComponent(mac) : '');

        var wrap = document.createElement('div');
        wrap.id = 'rd-buy';
        wrap.style.marginTop = '12px';
        wrap.innerHTML =
            '<p style="font-size:12px;color:#6c757d;margin:0 0 8px;line-height:1.4;">' +
            'No voucher yet? Buy one with EcoCash / InnBucks / Omari — you will be connected automatically, no code typing needed.</p>' +
            '<a id="rd-buy-btn" href="' + href + '" ' +
            'style="display:block;width:100%;box-sizing:border-box;padding:12px;border-radius:8px;' +
            'background:' + TEAL + ';color:#06232a;font-size:15px;font-weight:600;text-align:center;text-decoration:none;">' +
            'Buy a WiFi Voucher</a>' +
            // Fair-use notice (Starlink AUP; enforced on the router by
            // mikrotik/06-fair-use.rsc).
            '<p id="rd-fair-use" style="font-size:11px;color:#6c757d;margin:12px 0 0;line-height:1.4;">' +
            'By connecting you agree to our fair-use rules: no torrents or other file-sharing apps, ' +
            'no pirated movies, music or software, and nothing illegal. ' +
            'Breaking these rules ends your access without a refund.</p>';
        pane.appendChild(wrap);

        // Bird above the voucher input for a touch of the old design.
        var bird = document.createElement('div');
        bird.style.textAlign = 'center';
        bird.style.marginBottom = '4px';
        bird.innerHTML = BIRD_SVG;
        pane.insertBefore(bird, pane.firstChild);
    }, 400);

    /* ---------- 3. #rd-voucher= receiver ---------- */
    function banner(html) {
        var el = document.getElementById('rd-banner');
        if (!el) {
            el = document.createElement('div');
            el.id = 'rd-banner';
            el.style.display = 'none';
            el.style.background = 'rgba(30,186,185,0.15)';
            el.style.border = '1px solid ' + TEAL;
            el.style.padding = '10px 14px';
            el.style.borderRadius = '8px';
            el.style.marginBottom = '14px';
            el.style.fontSize = '13px';
            el.style.textAlign = 'center';
            var body = document.getElementById('mdlBodyMain');
            if (body) body.insertBefore(el, body.firstChild);
            else return;
        }
        el.innerHTML = html;
        el.style.display = 'block';
    }

    function stashGet(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } }
    function stashSet(k, v) { try { sessionStorage.setItem(k, v); } catch (e) {} }
    function stashDel(k) { try { sessionStorage.removeItem(k); } catch (e) {} }

    function submitCode(code) {
        var input = document.getElementById('txtVoucher');
        var btn = document.getElementById('btnConnect');
        if (!input || !btn) return false;
        // Switch to the voucher tab so the user sees what is happening.
        var tab = document.querySelector('[data-bs-target=\"#nav-voucher\"]');
        if (tab) { try { new bootstrap.Tab(tab).show(); } catch (e) { tab.click(); } }
        input.value = code;
        if (btn.disabled) return false;
        btn.click();
        return true;
    }

    function hasError() {
        var w = document.getElementById('alertWarn');
        return !!(w && w.classList.contains('show') && w.textContent.trim() !== '');
    }

    function receiveCode(code) {
        stashSet('rd_voucher_code', code);
        banner('Connecting you to the internet&hellip;');
        var tries = 0;
        var t = setInterval(function () {
            tries += 1;
            if (submitCode(code) || tries > 50) clearInterval(t); // ~15s max wait for engine
        }, 300);
    }

    // Dormant iframe receiver (kept for parity with the old router page).
    window.addEventListener('message', function (e) {
        if (e.origin !== 'https://njeremoto.jh.erpnext.com') return;
        var d = e.data || {};
        if (d.source !== 'rd-voucher' || !CODE_RE.test(d.code || '')) return;
        receiveCode(d.code);
    });

    // Returns true when it took over the screen (delivering, retrying or
    // showing a fresh purchase's code), so welcome back must stay out of it.
    function rescueCheck() {
        var m = /(?:^|[#&])rd-voucher=([^&#]+)/.exec(window.location.hash || '');
        if (m) {
            try { history.replaceState(null, '', window.location.pathname + window.location.search); } catch (e) {}
            var code = m[1];
            try { code = decodeURIComponent(code); } catch (e) {}
            if (CODE_RE.test(code)) { receiveCode(code); return true; }
        }
        var stashed = stashGet('rd_voucher_code');
        if (!stashed || !CODE_RE.test(stashed)) return false;
        if (!hasError()) { stashDel('rd_voucher_code'); stashDel('rd_voucher_attempts'); return false; }
        var attempts = parseInt(stashGet('rd_voucher_attempts') || '0', 10) + 1;
        stashSet('rd_voucher_attempts', String(attempts));
        if (attempts <= MAX_RETRIES) {
            banner('Reconnecting you&hellip; (attempt ' + attempts + ' of ' + (MAX_RETRIES + 1) + ')');
            setTimeout(function () { submitCode(stashed); }, 1000);
        } else {
            stashDel('rd_voucher_code'); stashDel('rd_voucher_attempts');
            banner('Auto-connect failed. Your voucher code is <b>' + stashed + '</b> — enter it below and press Connect.');
            var input = document.getElementById('txtVoucher');
            if (input) input.value = stashed;
        }
        return true;
    }

    /* ---------- 5. Temporary welcome-back tracker ---------- */
    // Events: miss (lookup found nothing), fail (network/CORS error or 8 s
    // timeout: a captive-portal browser problem shows up here), error (ERPNext
    // answered with a non-2xx status, sent as &status=), shown
    // (banner rendered), connect (Connect tapped).
    function track(event, mac, status) {
        try {
            var img = new Image();
            img.src = 'img/rd-wb.gif?e=' + encodeURIComponent(event) +
                '&mac=' + encodeURIComponent(mac || '') +
                (status ? '&status=' + encodeURIComponent(status) : '') + '&t=' + Date.now();
        } catch (e) {}
    }

    /* ---------- 4. Welcome back ---------- */
    function showWelcomeBack(code, plan, mac) {
        var tries = 0;
        var t = setInterval(function () {
            tries += 1;
            var pane = document.getElementById('nav-voucher');
            if (!pane || !document.getElementById('txtVoucher')) {
                if (tries > 50) clearInterval(t); // ~15s max wait for engine
                return;
            }
            clearInterval(t);
            if (document.getElementById('rd-welcome')) return;
            var box = document.createElement('div');
            box.id = 'rd-welcome';
            box.style.background = 'rgba(30,186,185,0.15)';
            box.style.border = '1px solid ' + TEAL;
            box.style.borderRadius = '8px';
            box.style.padding = '12px 14px';
            box.style.margin = '0 0 14px';
            box.style.textAlign = 'center';
            box.style.fontSize = '14px';
            var planLine = document.createElement('div');
            planLine.style.marginBottom = '4px';
            planLine.textContent = 'Welcome back! Your ' + (plan ? plan + ' ' : '') + 'voucher is';
            var codeLine = document.createElement('div');
            codeLine.style.fontSize = '20px';
            codeLine.style.fontWeight = '700';
            codeLine.style.letterSpacing = '0.5px';
            codeLine.style.margin = '2px 0 10px';
            codeLine.textContent = code;
            var btn = document.createElement('a');
            btn.href = '#';
            btn.id = 'rd-welcome-connect';
            btn.textContent = 'Connect';
            btn.setAttribute('style', 'display:block;padding:10px;border-radius:8px;background:' + TEAL +
                ';color:#06232a;font-weight:600;text-decoration:none;');
            btn.addEventListener('click', function (e) {
                e.preventDefault();
                track('connect', mac);
                submitCode(code);
            });
            box.appendChild(planLine);
            box.appendChild(codeLine);
            box.appendChild(btn);
            pane.insertBefore(box, pane.firstChild);
            var input = document.getElementById('txtVoucher');
            if (input && !input.value) input.value = code;
            track('shown', mac);
        }, 300);
    }

    function welcomeBackCheck() {
        // Skip when a fresh purchase is being delivered (#rd-voucher=) or is
        // being retried from the stash: that flow already connects the device.
        if (/(?:^|[#&])rd-voucher=/.test(window.location.hash || '')) return;
        if (stashGet('rd_voucher_code')) return;
        var mac = deviceMac();
        if (!mac || !window.fetch) return;
        var done = false;
        // Abort on timeout so an unanswered request doesn't hold a connection
        // open on a not-yet-authenticated captive network.
        var ctl = window.AbortController ? new AbortController() : null;
        var timer = setTimeout(function () {
            done = true;
            if (ctl) ctl.abort();
            track('fail', mac);
        }, 8000);
        var opts = { credentials: 'omit' };
        if (ctl) opts.signal = ctl.signal;
        fetch(WELCOME_API + '?mac=' + encodeURIComponent(mac), opts)
            .then(function (r) {
                if (r.ok) return r.json();
                if (!done) { done = true; clearTimeout(timer); track('error', mac, r.status); }
                return null;
            })
            .then(function (d) {
                if (done) return;
                done = true;
                clearTimeout(timer);
                var m = (d && d.message) || {};
                if (m.found && CODE_RE.test(m.voucher_code || '')) {
                    showWelcomeBack(m.voucher_code, typeof m.plan === 'string' ? m.plan : '', mac);
                } else {
                    track('miss', mac);
                }
            })
            .catch(function () { // best effort: never block login
                if (done) return;
                done = true;
                clearTimeout(timer);
                track('fail', mac);
            });
    }

    function onReady() {
        if (!rescueCheck()) welcomeBackCheck();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', onReady);
    } else {
        onReady();
    }
})();

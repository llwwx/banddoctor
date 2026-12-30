/**
 * banddoctor JavaScript engine — exact port of src/banddoctor/{core,readers,render}.py.
 * Zero dependencies; runs identically in browsers (window.BandDoctor) and Node.js (module.exports).
 */
(function (root) {
  "use strict";

  var PASS = "PASS";
  var WARN = "WARN";
  var FAIL = "FAIL";
  var INFO = "INFO";
  var PLAUSIBLE_NM = [100.0, 20000.0];

  var UNITS = {
    nm: "nm", nanometer: "nm", nanometers: "nm", nanometre: "nm", nanometres: "nm",
    um: "um", "\u00b5m": "um", "\u03bcm": "um", mum: "um", micron: "um", microns: "um",
    micrometer: "um", micrometers: "um", micrometre: "um", micrometres: "um"
  };

  var ALIAS = {
    wavelength: "wavelength", wavelengths: "wavelength", wl: "wavelength",
    center: "wavelength", centre: "wavelength", lambda: "wavelength", "band center": "wavelength",
    fwhm: "fwhm", bandwidth: "fwhm",
    bbl: "bbl", good: "bbl", valid: "bbl", "good band": "bbl"
  };

  var UNIT_RE = /^(.*?)[\s_(\[]+([a-z\u00b5\u03bc]+)[)\]]?$/;

  var DEFAULT_CFG = { pass_coverage: 0.98, fail_coverage: 0.60, fail_shift: 0.20 };

  // Shared palette matching src/banddoctor/render.py, scripts/figstyle.py, and space/style.css.
  var PALETTE = {
    PASS: "#3C5488", WARN: "#E39B2D", FAIL: "#D6402B",
    support: "#00A087", gap: "#F6E4DD",
    ink: "#1F1F1F", muted: "#6E6E6E", grid: "#E6E6E6", valid: "#7A7A7A"
  };
  var FONT = "Arial, Helvetica, 'DejaVu Sans', sans-serif";

  function arrMin(a) {
    var m = a[0];
    for (var i = 1; i < a.length; i++) if (a[i] < m) m = a[i];
    return m;
  }

  function arrMax(a) {
    var m = a[0];
    for (var i = 1; i < a.length; i++) if (a[i] > m) m = a[i];
    return m;
  }

  function bisectLeft(a, x) {
    var lo = 0, hi = a.length;
    while (lo < hi) {
      var mid = (lo + hi) >>> 1;
      if (a[mid] < x) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  function bisectRight(a, x) {
    var lo = 0, hi = a.length;
    while (lo < hi) {
      var mid = (lo + hi) >>> 1;
      if (x < a[mid]) hi = mid;
      else lo = mid + 1;
    }
    return lo;
  }

  function normalizeUnits(raw) {
    if (raw === null || raw === undefined) return null;
    var k = String(raw).trim().replace(/^["'{}]+|["'{}]+$/g, "").toLowerCase().replace(/ /g, "");
    return Object.prototype.hasOwnProperty.call(UNITS, k) ? UNITS[k] : null;
  }

  function nmFactor(units) {
    return units === "nm" ? 1.0 : 1000.0;
  }

  function fmtG(v) {
    if (!Number.isFinite(v)) return String(v);
    if (v === 0) return "0";
    var s = Number(v.toPrecision(6)).toString();
    return s;
  }

  function _seg(x0, y0, x1, y1, u) {
    var yu = y0 + (y1 - y0) * (u - x0) / (x1 - x0);
    var h = u - x0;
    return [h * (y0 + yu) / 2, h * (x0 * (2 * y0 + yu) + u * (y0 + 2 * yu)) / 6];
  }

  function TargetBand(name, wavelength, response) {
    this.name = name;
    this.wavelength = wavelength;
    this.response = response;
    var x0 = wavelength[0];
    var n = wavelength.length;
    var x = new Array(n);
    for (var i = 0; i < n; i++) x[i] = wavelength[i] - x0;
    var p0 = new Array(n);
    var p1 = new Array(n);
    p0[0] = 0.0;
    p1[0] = 0.0;
    var a0 = 0.0, a1 = 0.0;
    for (var k = 0; k < n - 1; k++) {
      var m = _seg(x[k], response[k], x[k + 1], response[k + 1], x[k + 1]);
      a0 += m[0];
      a1 += m[1];
      p0[k + 1] = a0;
      p1[k + 1] = a1;
    }
    this._x = x;
    this._p0 = p0;
    this._p1 = p1;
    this._x0 = x0;
    this._x1 = wavelength[n - 1];
    this._end = x[n - 1];
    this.total = a0;
    this._rel_c = a1 / a0;
    this.center = x0 + this._rel_c;
    this.width = a0 / arrMax(response);
  }

  TargetBand.prototype.cum = function (u) {
    var d = u - this._x0;
    if (d <= 0.0) return [0.0, 0.0];
    if (d >= this._end) return [this._p0[this._p0.length - 1], this._p1[this._p1.length - 1]];
    var x = this._x, y = this.response;
    var k = bisectRight(x, d) - 1;
    var m = _seg(x[k], y[k], x[k + 1], y[k + 1], d);
    return [this._p0[k] + m[0], this._p1[k] + m[1]];
  };

  function makeIssue(code, severity, message, blocking) {
    return { code: code, severity: severity, message: message, blocking: Boolean(blocking) };
  }

  // --------------------------------------------------------------------------- M1
  function _finite(a, name, out) {
    if (!a || a.length === 0) return a;
    var sum = 0.0;
    for (var i = 0; i < a.length; i++) sum += a[i];
    if (Number.isFinite(sum)) return a;
    var fin = [];
    for (var j = 0; j < a.length; j++) if (Number.isFinite(a[j])) fin.push(a[j]);
    if (fin.length !== a.length) {
      out.push(makeIssue("NONFINITE", FAIL, name + " contains NaN/Inf", true));
    }
    return fin;
  }

  function checkHeader(meta) {
    var wl = meta.wavelength || [];
    if (!wl.length) {
      return [makeIssue("NO_WAVELENGTH", FAIL, "no wavelength values declared", true)];
    }
    var out = [];
    var wl_f = _finite(wl, "wavelength", out);
    var fw_f = _finite(meta.fwhm, "fwhm", out);
    var bbl_f = _finite(meta.bbl, "bbl", out);
    var n = (meta.bands === null || meta.bands === undefined) ? wl.length : meta.bands;
    var origin = meta.origin || "<memory>";
    if ((meta.bands === null || meta.bands === undefined) && origin.toLowerCase().slice(-4) === ".hdr") {
      out.push(makeIssue("BANDS_MISSING", WARN, "header has no 'bands' field; lengths checked against wavelength", false));
    }
    var pairs = [["wavelength", wl], ["fwhm", meta.fwhm], ["bbl", meta.bbl]];
    for (var p = 0; p < pairs.length; p++) {
      var arr = pairs[p][1];
      if (arr !== null && arr !== undefined && arr.length !== n) {
        out.push(makeIssue("LEN_" + pairs[p][0].toUpperCase(), FAIL,
          "bands = " + n + " but " + pairs[p][0] + " has " + arr.length + " values", true));
      }
    }
    var ordered = true;
    for (var i = 0; i < wl.length - 1; i++) {
      if (!(wl[i] < wl[i + 1])) { ordered = false; break; }
    }
    var units = normalizeUnits(meta.units);
    if (meta.units === null || meta.units === undefined || !String(meta.units).trim()) {
      out.push(makeIssue("UNITS_MISSING", FAIL, "wavelength units not declared; refusing to guess", true));
    } else if (units === null) {
      out.push(makeIssue("UNITS_UNKNOWN", FAIL, "wavelength units '" + meta.units + "' not recognised (nm or um)", true));
    } else if (wl_f && wl_f.length) {
      var lo_r = (ordered && wl_f === wl) ? wl[0] : arrMin(wl_f);
      var hi_r = (ordered && wl_f === wl) ? wl[wl.length - 1] : arrMax(wl_f);
      var f = nmFactor(units);
      var lo = lo_r * f, hi = hi_r * f;
      if (lo < PLAUSIBLE_NM[0] || hi > PLAUSIBLE_NM[1]) {
        var alt = units === "nm" ? "um" : "nm";
        var af = nmFactor(alt);
        var fits = PLAUSIBLE_NM[0] <= lo_r * af && hi_r * af <= PLAUSIBLE_NM[1];
        var hint = fits ? "; consistent with '" + alt + "'" : "";
        out.push(makeIssue("UNITS_MAGNITUDE", FAIL,
          "declared '" + meta.units + "' but values span " + fmtG(lo_r) + "-" + fmtG(hi_r) +
          " (" + fmtG(lo) + "-" + fmtG(hi) + " nm), outside " +
          PLAUSIBLE_NM[0] + "-" + PLAUSIBLE_NM[1] + " nm" + hint, true));
      }
    }
    if (!ordered) {
      var dups = [], invs = [];
      for (var q = 0; q < wl.length - 1; q++) {
        if (wl[q] === wl[q + 1]) dups.push(q);
        else if (wl[q] > wl[q + 1]) invs.push(q);
      }
      var checks = [
        ["DUPLICATE_WAVELENGTH", dups, "repeated wavelength"],
        ["ORDER_INVERSION", invs, "wavelength decreases (detector junction or unsorted)"]
      ];
      for (var c = 0; c < checks.length; c++) {
        var idx = checks[c][1];
        if (idx.length) {
          var parts = [];
          for (var m = 0; m < Math.min(idx.length, 4); m++) {
            var ii = idx[m];
            parts.push("band " + (ii + 1) + "->" + (ii + 2) + ": " + fmtG(wl[ii]) + " -> " + fmtG(wl[ii + 1]));
          }
          var more = idx.length > 4 ? " (+" + (idx.length - 4) + " more)" : "";
          out.push(makeIssue(checks[c][0], FAIL, checks[c][2] + " at " + parts.join("; ") + more, false));
        }
      }
    }
    if (fw_f && fw_f.length && arrMin(fw_f) <= 0) {
      out.push(makeIssue("FWHM_NONPOSITIVE", FAIL, "fwhm contains values <= 0", true));
    }
    if (bbl_f && bbl_f.length) {
      for (var b = 0; b < bbl_f.length; b++) {
        if (bbl_f[b] !== 0 && bbl_f[b] !== 1) {
          out.push(makeIssue("BBL_VALUE", FAIL, "bbl must contain only 0 or 1", true));
          break;
        }
      }
    }
    var badBands = meta.bad_bands || [];
    for (var bi = 0; bi < badBands.length; bi++) {
      if (badBands[bi] < 0 || badBands[bi] >= wl.length) {
        out.push(makeIssue("BAD_BAND_INDEX", FAIL, "--bad-bands refers to bands outside 1-" + wl.length, true));
        break;
      }
    }
    if (meta.fwhm === null || meta.fwhm === undefined) {
      out.push(makeIssue("NO_FWHM", INFO, "no fwhm: support built from the local sampling step", false));
    }
    return out;
  }

  // --------------------------------------------------------------------------- M2
  function _medianPos(vals) {
    var near = [];
    for (var i = 0; i < vals.length; i++) if (vals[i] > 0) near.push(vals[i]);
    if (!near.length) return null;
    near.sort(function (a, b) { return a - b; });
    var n = near.length;
    return (n & 1) ? near[n >>> 1] : (near[(n >>> 1) - 1] + near[n >>> 1]) / 2;
  }

  function localSteps(centers, win) {
    var window = win === undefined ? 2 : win;
    var n = centers.length;
    var out = new Array(n);
    for (var k = 0; k < n; k++) out[k] = null;
    if (n < 2) return out;
    var sortedOk = true;
    for (var i = 0; i < n - 1; i++) {
      if (centers[i] > centers[i + 1]) { sortedOk = false; break; }
    }
    var order = null, s = centers;
    if (!sortedOk) {
      order = new Array(n);
      for (var j = 0; j < n; j++) order[j] = j;
      order.sort(function (a, b) {
        var d = centers[a] - centers[b];
        return d !== 0 ? d : a - b;
      });
      s = new Array(n);
      for (var t = 0; t < n; t++) s[t] = centers[order[t]];
    }
    var gaps = new Array(n - 1);
    for (var g = 0; g < n - 1; g++) gaps[g] = s[g + 1] - s[g];
    for (var r = 0; r < n; r++) {
      var lo = Math.max(0, r - window);
      var hi = Math.min(gaps.length, r + window);
      var val = _medianPos(gaps.slice(lo, hi));
      out[sortedOk ? r : order[r]] = val;
    }
    return out;
  }

  function buildSupport(centers, fwhm, valid, tolArg) {
    var tol = tolArg === undefined ? 0.5 : tolArg;
    if (!centers.length) return [];
    var widths = (fwhm !== null && fwhm !== undefined) ? fwhm : localSteps(centers);
    var cs = [], ws = [];
    for (var i = 0; i < centers.length; i++) {
      if (valid[i] && widths[i]) {
        cs.push(centers[i]);
        ws.push(widths[i]);
      }
    }
    if (!cs.length) return [];
    var out = [];
    for (var pass = 0; pass < 2; pass++) {
      var w0 = ws[0];
      var cur_lo = cs[0] - w0 * 0.5;
      var cur_hi = cs[0] + w0 * 0.5;
      var cur_w = w0;
      var prev_lo = cur_lo;
      var unsorted = false;
      out = [];
      for (var j = 1; j < cs.length; j++) {
        var c = cs[j], w = ws[j], hw = w * 0.5;
        var lo = c - hw, hi = c + hw;
        if (lo < prev_lo) { unsorted = true; break; }
        prev_lo = lo;
        if (lo <= cur_hi) {
          if (hi > cur_hi || (hi === cur_hi && w > cur_w)) {
            cur_hi = hi;
            cur_w = w;
          }
        } else if (lo - cur_hi <= tol * (cur_w < w ? cur_w : w)) {
          cur_hi = hi;
          cur_w = w;
        } else {
          out.push([cur_lo, cur_hi]);
          cur_lo = lo;
          cur_hi = hi;
          cur_w = w;
        }
      }
      if (!unsorted) {
        out.push([cur_lo, cur_hi]);
        break;
      }
      var idx = new Array(cs.length);
      for (var m = 0; m < cs.length; m++) idx[m] = m;
      idx.sort(function (a, b) {
        var la = cs[a] - ws[a] * 0.5, lb = cs[b] - ws[b] * 0.5;
        if (la !== lb) return la - lb;
        var ha = cs[a] + ws[a] * 0.5, hb = cs[b] + ws[b] * 0.5;
        if (ha !== hb) return ha - hb;
        return ws[a] - ws[b];
      });
      var ncs = new Array(cs.length), nws = new Array(ws.length);
      for (var q = 0; q < idx.length; q++) {
        ncs[q] = cs[idx[q]];
        nws[q] = ws[idx[q]];
      }
      cs = ncs;
      ws = nws;
    }
    if (out.length < 2 || tol <= 0.0) return out;
    var los = new Array(cs.length), his = new Array(cs.length);
    for (var u = 0; u < cs.length; u++) {
      los[u] = cs[u] - ws[u] * 0.5;
      his[u] = cs[u] + ws[u] * 0.5;
    }
    var max_w = arrMax(ws);
    var reach = tol * max_w;
    var back = reach + max_w;
    var merged = [out[0]];
    for (var s = 1; s < out.length; s++) {
      var nxt = out[s];
      var left = merged[merged.length - 1][1];
      var right = nxt[0];
      var a0 = bisectLeft(los, right - back);
      var c0 = bisectLeft(los, right);
      var c1 = bisectRight(los, left + reach);
      var bridge = false;
      for (var ci = c0; ci < c1 && !bridge; ci++) {
        var c_lo = los[ci], c_w = ws[ci];
        for (var ai = a0; ai < c0; ai++) {
          var a_w = ws[ai];
          if (c_lo - his[ai] <= tol * (a_w < c_w ? a_w : c_w)) {
            bridge = true;
            break;
          }
        }
      }
      if (bridge) merged[merged.length - 1] = [merged[merged.length - 1][0], nxt[1]];
      else merged.push(nxt);
    }
    return merged;
  }

  // --------------------------------------------------------------------------- M3
  function measure(band, support, hisArg) {
    var x0 = band._x0, x1 = band._x1, t0 = band.total;
    var his = hisArg;
    if (!his) {
      his = new Array(support.length);
      for (var i = 0; i < support.length; i++) his[i] = support[i][1];
    }
    var k = bisectLeft(his, x0);
    if (k < support.length && support[k][0] <= x0 && support[k][1] >= x1) {
      return { center: band.center, width: band.width, coverage: 1.0, shift: 0.0, gaps: [] };
    }
    var c0 = 0.0, c1 = 0.0, prev0 = 0.0;
    var gaps = [];
    var cursor = x0;
    while (k < support.length && support[k][0] < x1) {
      var a = support[k][0] > x0 ? support[k][0] : x0;
      var b = support[k][1] < x1 ? support[k][1] : x1;
      var p = band.cum(a);
      if (a > cursor && p[0] > prev0) {
        gaps.push({ lo: cursor, hi: a, lost: (p[0] - prev0) / t0 });
      }
      var q = band.cum(b);
      c0 += q[0] - p[0];
      c1 += q[1] - p[1];
      prev0 = q[0];
      cursor = b;
      k += 1;
    }
    if (cursor < x1 && t0 > prev0) {
      gaps.push({ lo: cursor, hi: x1, lost: (t0 - prev0) / t0 });
    }
    return {
      center: band.center,
      width: band.width,
      coverage: c0 / t0,
      shift: c0 > 0 ? (c1 / c0 - band._rel_c) : null,
      gaps: gaps
    };
  }

  function decide(coverage, shift, width, cfgArg) {
    var cfg = cfgArg || DEFAULT_CFG;
    if (!coverage || shift === null || shift === undefined) {
      return [FAIL, ["no valid input under the response"]];
    }
    if (coverage >= cfg.pass_coverage) {
      return [PASS, []];
    }
    var rel = Math.abs(shift) / width;
    var sign = shift >= 0 ? "+" : "";
    var reasons = [
      "coverage " + (coverage * 100).toFixed(1) + "%",
      "center shift " + sign + shift.toFixed(2) + " nm (" + (rel * 100).toFixed(1) + "% of width)"
    ];
    return [(coverage < cfg.fail_coverage || rel > cfg.fail_shift) ? FAIL : WARN, reasons];
  }

  function audit(meta, sensorName, bands, cfgArg, parseIssues) {
    var cfg = cfgArg ? {
      pass_coverage: cfgArg.pass_coverage !== undefined ? cfgArg.pass_coverage : DEFAULT_CFG.pass_coverage,
      fail_coverage: cfgArg.fail_coverage !== undefined ? cfgArg.fail_coverage : DEFAULT_CFG.fail_coverage,
      fail_shift: cfgArg.fail_shift !== undefined ? cfgArg.fail_shift : DEFAULT_CFG.fail_shift
    } : DEFAULT_CFG;
    var issues = (parseIssues ? parseIssues.slice() : []).concat(checkHeader(meta));
    var units = normalizeUnits(meta.units);
    var wl = meta.wavelength ? meta.wavelength.slice() : [];
    var support = [];
    var valid = [];
    var results = [];
    var mode, n_valid = 0;

    var blockingCodes = {};
    var hasBlocking = false;
    for (var ii = 0; ii < issues.length; ii++) {
      if (issues[ii].blocking) {
        hasBlocking = true;
        blockingCodes[issues[ii].code] = true;
      }
    }
    if (hasBlocking) {
      var why = "blocked by header: " + Object.keys(blockingCodes).sort().join(", ");
      for (var bi = 0; bi < bands.length; bi++) {
        var tb = bands[bi];
        results.push({
          name: tb.name, center: tb.center, width: tb.width,
          coverage: null, shift: null, gaps: [], verdict: FAIL, reasons: [why]
        });
      }
      mode = "blocked";
    } else {
      var f = nmFactor(units);
      valid = new Array(wl.length);
      if (meta.bbl === null || meta.bbl === undefined) {
        for (var v = 0; v < wl.length; v++) valid[v] = true;
      } else {
        for (var vb = 0; vb < wl.length; vb++) valid[vb] = meta.bbl[vb] !== 0;
      }
      var badBands = meta.bad_bands || [];
      for (var bb = 0; bb < badBands.length; bb++) valid[badBands[bb]] = false;
      for (var nv = 0; nv < valid.length; nv++) if (valid[nv]) n_valid += 1;
      if (f !== 1.0) {
        for (var w = 0; w < wl.length; w++) wl[w] = wl[w] * f;
      }
      var fw = null;
      if (meta.fwhm && meta.fwhm.length) {
        if (f === 1.0) fw = meta.fwhm;
        else {
          fw = new Array(meta.fwhm.length);
          for (var fi = 0; fi < meta.fwhm.length; fi++) fw[fi] = meta.fwhm[fi] * f;
        }
      }
      support = buildSupport(wl, fw, valid);
      var his = new Array(support.length);
      for (var hi = 0; hi < support.length; hi++) his[hi] = support[hi][1];
      for (var j = 0; j < bands.length; j++) {
        var b = bands[j];
        var m = measure(b, support, his);
        var d = decide(m.coverage, m.shift, m.width, cfg);
        results.push({
          name: b.name, center: m.center, width: m.width,
          coverage: m.coverage, shift: m.shift, gaps: m.gaps,
          verdict: d[0], reasons: d[1]
        });
      }
      mode = (meta.fwhm && meta.fwhm.length) ? "fwhm" : "sampling";
    }

    var verdict = PASS;
    for (var iv = 0; iv < issues.length; iv++) {
      if (issues[iv].severity === FAIL) { verdict = FAIL; break; }
      if (issues[iv].severity === WARN) verdict = WARN;
    }
    if (verdict !== FAIL) {
      for (var rv = 0; rv < results.length; rv++) {
        if (results[rv].verdict === FAIL) { verdict = FAIL; break; }
        if (results[rv].verdict === WARN) verdict = WARN;
      }
    }
    var source = new Array(wl.length);
    for (var si = 0; si < wl.length; si++) source[si] = [wl[si], Boolean(valid[si])];
    var counts = { PASS: 0, WARN: 0, FAIL: 0 };
    for (var ci = 0; ci < results.length; ci++) counts[results[ci].verdict] += 1;
    return {
      origin: meta.origin || "<memory>",
      sensor: sensorName,
      units: units,
      n_bands: (meta.bands === null || meta.bands === undefined) ? wl.length : meta.bands,
      n_valid: n_valid,
      issues: issues,
      support: support,
      bands: results,
      verdict: verdict,
      mode: mode,
      source: source,
      counts: counts
    };
  }

  // --------------------------------------------------------------------------- Readers
  function _key(raw) {
    return String(raw).trim().toLowerCase().replace(/[\s_]+/g, " ");
  }

  function _parseFloatStrict(raw) {
    var s = String(raw).trim();
    if (!s) return { ok: false, val: NaN };
    if (/^[+-]?nan$/i.test(s)) return { ok: true, val: NaN };
    if (/^\+?inf(?:inity)?$/i.test(s)) return { ok: true, val: Infinity };
    if (/^-inf(?:inity)?$/i.test(s)) return { ok: true, val: -Infinity };
    if (/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(s)) {
      return { ok: true, val: Number(s) };
    }
    return { ok: false, val: NaN };
  }

  function _numbers(items, name, issues) {
    var out = [];
    for (var i = 0; i < items.length; i++) {
      var item = String(items[i]).trim();
      var p = _parseFloatStrict(item);
      if (p.ok) out.push(p.val);
      else issues.push(makeIssue("NONNUMERIC", FAIL, name + "[" + i + "] = '" + item + "' is not a number", true));
    }
    return out;
  }

  function parseEnviHeader(text, originArg) {
    var origin = originArg || "<hdr>";
    var body = text.replace(/^\ufeff/, "");
    if (!body.trimStart().toUpperCase().startsWith("ENVI")) {
      throw new Error(origin + ": not an ENVI header (first token must be 'ENVI')");
    }
    var fields = {}, buf = "";
    var lines = body.split(/\r?\n/);
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i] + "\n";
      if (!buf && (line.indexOf("=") === -1 || line.trimStart().startsWith(";"))) continue;
      buf += line;
      var opens = (buf.match(/\{/g) || []).length;
      var closes = (buf.match(/\}/g) || []).length;
      if (opens > closes) continue;
      var eq = buf.indexOf("=");
      var k = buf.slice(0, eq), v = buf.slice(eq + 1);
      fields[_key(k)] = v.trim();
      buf = "";
    }
    if (buf) {
      var badKey = buf.split("=")[0].trim();
      throw new Error(origin + ": unterminated '{' in field '" + badKey + "'");
    }
    var issues = [];
    function arr(name) {
      if (!Object.prototype.hasOwnProperty.call(fields, name)) return null;
      var inner = fields[name].trim().replace(/^\{+|\}+$/g, "");
      var parts = inner.split(",").filter(function (s) { return s.trim().length > 0; });
      return _numbers(parts, name, issues);
    }
    var bandsRaw = Object.prototype.hasOwnProperty.call(fields, "bands") ? fields.bands : null;
    var bands = null;
    if (bandsRaw !== null) {
      if (/^\d+$/.test(bandsRaw.trim())) bands = parseInt(bandsRaw.trim(), 10);
      else issues.push(makeIssue("NONNUMERIC", FAIL, "bands = '" + bandsRaw + "' is not an integer", true));
    }
    var unitsRaw = Object.prototype.hasOwnProperty.call(fields, "wavelength units") ? fields["wavelength units"] : null;
    var units = unitsRaw ? unitsRaw.replace(/^[\{\}\s]+|[\{\}\s]+$/g, "") : null;
    return [
      {
        wavelength: arr("wavelength"), fwhm: arr("fwhm"), bbl: arr("bbl"),
        units: units || null, bands: bands, origin: origin, bad_bands: []
      },
      issues
    ];
  }

  function _splitCsvLine(line, delim) {
    var out = [], cur = "", inQ = false;
    for (var i = 0; i < line.length; i++) {
      var ch = line[i];
      if (inQ) {
        if (ch === '"' && line[i + 1] === '"') { cur += '"'; i += 1; }
        else if (ch === '"') inQ = false;
        else cur += ch;
      } else {
        if (ch === '"') inQ = true;
        else if (ch === delim) { out.push(cur); cur = ""; }
        else cur += ch;
      }
    }
    out.push(cur);
    return out;
  }

  function _table(text) {
    var units = null, lines = [];
    var rawLines = text.replace(/^\ufeff/, "").split(/\r?\n/);
    for (var i = 0; i < rawLines.length; i++) {
      var s = rawLines[i].trim();
      var m = s.match(/^#\s*(?:wavelength[\s_]*)?units?\s*[:=]\s*(.+)$/i);
      if (m) units = m[1].trim();
      else if (s && !s.startsWith("#")) lines.push(s);
    }
    var sample = lines.join("\n");
    var semi = (sample.match(/;/g) || []).length;
    var comma = (sample.match(/,/g) || []).length;
    var delim = semi > comma ? ";" : (sample.indexOf("\t") !== -1 && comma === 0 ? "\t" : ",");
    var rows = [];
    for (var r = 0; r < lines.length; r++) rows.push(_splitCsvLine(lines[r], delim));
    return [rows, units];
  }

  function _column(name) {
    var k = _key(name);
    var m = k.match(UNIT_RE);
    if (!Object.prototype.hasOwnProperty.call(ALIAS, k) && m && Object.prototype.hasOwnProperty.call(ALIAS, m[1].trim())) {
      return [ALIAS[m[1].trim()], m[2]];
    }
    return [Object.prototype.hasOwnProperty.call(ALIAS, k) ? ALIAS[k] : k, null];
  }

  function parseCsv(text, originArg) {
    var origin = originArg || "<csv>";
    var tbl = _table(text);
    var rows = tbl[0], units = tbl[1];
    if (!rows.length) throw new Error(origin + ": no data rows");
    var names, data;
    var p0 = _parseFloatStrict(rows[0][0]);
    if (p0.ok) {
      names = ["wavelength", "fwhm", "bbl"].slice(0, rows[0].length);
      data = rows;
    } else {
      var cols = rows[0].map(_column);
      names = cols.map(function (c) { return c[0]; });
      data = rows.slice(1);
      if (!units) {
        for (var ci = 0; ci < cols.length; ci++) {
          if (cols[ci][0] === "wavelength" && cols[ci][1]) { units = cols[ci][1]; break; }
        }
      }
    }
    if (names.indexOf("wavelength") === -1) {
      throw new Error(origin + ": no wavelength column (header: " + rows[0].join(",") + ")");
    }
    var issues = [];
    function col(n) {
      var j = names.indexOf(n);
      if (j === -1) return null;
      var items = [];
      for (var r = 0; r < data.length; r++) {
        if (j < data[r].length && data[r][j].trim()) items.push(data[r][j]);
      }
      return _numbers(items, n, issues);
    }
    return [
      {
        wavelength: col("wavelength"), fwhm: col("fwhm"), bbl: col("bbl"),
        units: units, bands: null, origin: origin, bad_bands: []
      },
      issues
    ];
  }

  function parseJson(text, originArg) {
    var origin = originArg || "<json>";
    var obj;
    try { obj = JSON.parse(text); } catch (e) { throw new Error(origin + ": invalid JSON (" + e.message + ")"); }
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
      throw new Error(origin + ": top level must be an object");
    }
    var d = {}, keys = Object.keys(obj);
    for (var i = 0; i < keys.length; i++) d[_key(keys[i])] = obj[keys[i]];
    var issues = [];
    function arr() {
      var v = null;
      for (var a = 0; a < arguments.length; a++) {
        if (d[arguments[a]] !== undefined && d[arguments[a]] !== null) { v = d[arguments[a]]; break; }
      }
      if (v !== null && !Array.isArray(v)) throw new Error(origin + ": '" + arguments[0] + "' must be a list");
      return v === null ? null : _numbers(v, arguments[0], issues);
    }
    var wl = arr("wavelength", "wavelengths");
    if (wl === null) throw new Error(origin + ": missing 'wavelength'");
    var units = null;
    if (d["wavelength units"] !== undefined && d["wavelength units"] !== null) units = String(d["wavelength units"]);
    else if (d.units !== undefined && d.units !== null) units = String(d.units);
    var bands = d.bands !== undefined ? d.bands : null;
    if (bands !== null && (typeof bands !== "number" || !Number.isInteger(bands))) {
      issues.push(makeIssue("NONNUMERIC", FAIL, "bands = " + JSON.stringify(bands) + " is not an integer", true));
      bands = null;
    }
    return [
      { wavelength: wl, fwhm: arr("fwhm"), bbl: arr("bbl"), units: units, bands: bands, origin: origin, bad_bands: [] },
      issues
    ];
  }

  function maskImpact(original, masked) {
    if (original.mode === "blocked" || masked.mode === "blocked") {
      return { comparable: false, removed: null, changes: [] };
    }
    var changes = [];
    masked.bands.forEach(function (after, i) {
      var before = original.bands[i];
      if (before.verdict === after.verdict && Math.abs(before.coverage - after.coverage) <= 1e-12) return;
      changes.push({
        name: after.name, before: before.verdict, after: after.verdict,
        coverage_before: before.coverage, coverage_after: after.coverage
      });
    });
    return { comparable: true, removed: original.n_valid - masked.n_valid, changes: changes };
  }

  function parseBandSpec(spec, size) {
    var out = [];
    var parts = String(spec || "").split(",");
    for (var i = 0; i < parts.length; i++) {
      var p = parts[i].trim();
      if (!p) continue;
      var dash = p.indexOf("-");
      var aStr = dash === -1 ? p : p.slice(0, dash);
      var bStr = dash === -1 ? p : p.slice(dash + 1);
      if (!/^\d+$/.test(aStr.trim()) || !/^\d+$/.test(bStr.trim())) throw new Error("bad band range '" + p + "'");
      var lo = parseInt(aStr, 10), hi = parseInt(bStr, 10);
      if (lo < 1 || hi < lo) throw new Error("bad band range '" + p + "'");
      if (size !== undefined && hi > size) return [size];
      for (var k = lo - 1; k < hi; k++) out.push(k);
    }
    return out;
  }

  function loadSourceText(text, ext, origin) {
    var e = (ext || "").toLowerCase();
    if (!e) {
      var t = text.replace(/^\ufeff/, "").trimStart();
      if (t.toUpperCase().startsWith("ENVI")) e = ".hdr";
      else if (t.startsWith("{")) e = ".json";
      else e = ".csv";
    }
    if (e === ".hdr") return parseEnviHeader(text, origin);
    if (e === ".csv" || e === ".txt") return parseCsv(text, origin);
    if (e === ".json") return parseJson(text, origin);
    throw new Error(origin + ": unsupported extension '" + ext + "' (use .hdr, .csv or .json)");
  }

  function _buildBand(name, wl, resp) {
    if (wl.length !== resp.length || wl.length < 2) {
      throw new Error("SRF band '" + name + "': need >= 2 samples with matching lengths");
    }
    for (var i = 0; i < wl.length - 1; i++) {
      if (wl[i + 1] <= wl[i]) throw new Error("SRF band '" + name + "': wavelengths must be strictly increasing");
    }
    var minR = arrMin(resp), maxR = arrMax(resp);
    if (minR < 0 || maxR <= 0) throw new Error("SRF band '" + name + "': response must be >= 0 and not all zero");
    var first = -1, last = -1;
    for (var j = 0; j < resp.length; j++) {
      if (resp[j] > 0) { if (first === -1) first = j; last = j; }
    }
    var a = Math.max(0, first - 1), b = Math.min(wl.length, last + 2);
    var rNorm = [];
    for (var k = a; k < b; k++) rNorm.push(resp[k] / maxR);
    return new TargetBand(name, wl.slice(a, b), rNorm);
  }

  function loadSensorFromLibrary(library, sensorId) {
    var key = String(sensorId).toLowerCase().replace(/[-_]/g, "");
    var s = library.sensors[key];
    if (!s) throw new Error("unknown sensor '" + sensorId + "'");
    var bands = s.bands.map(function (b) {
      var wl = b.wavelength ? b.wavelength.map(Number) : b.response.map(function (_, i) { return b.start + i * b.step; });
      return _buildBand(b.name, wl, b.response.map(Number));
    });
    return [s.name, bands];
  }

  function loadSrfText(text, ext, unitsOverride, originArg) {
    var origin = originArg || "<srf>";
    var e = (ext || "").toLowerCase();
    if (e === ".json") {
      var obj = JSON.parse(text.replace(/^\ufeff/, ""));
      var u = normalizeUnits(unitsOverride || obj.units);
      if (!u) throw new Error(origin + ": SRF units missing or unknown; declare 'units' (nm or um)");
      var f = nmFactor(u);
      var bands = obj.bands.map(function (b) {
        var wl = b.wavelength ? b.wavelength.map(function (x) { return Number(x) * f; })
          : b.response.map(function (_, i) { return (b.start + i * b.step) * f; });
        return _buildBand(b.name, wl, b.response.map(Number));
      });
      return [obj.name || origin, bands];
    }
    var tbl = _table(text);
    var rows = tbl[0], fileUnits = tbl[1];
    if (rows.length < 3 || !/^\s*(wavelength|wl|lambda)/i.test(rows[0][0])) {
      throw new Error(origin + ": SRF table needs a wavelength column, a header and >= 2 rows");
    }
    var u2 = normalizeUnits(unitsOverride || _column(rows[0][0])[1] || fileUnits);
    if (!u2) throw new Error(origin + ": SRF units missing or unknown; name the column wavelength_nm or wavelength_um");
    var f2 = nmFactor(u2);
    var wl2 = [], data = [];
    for (var r = 1; r < rows.length; r++) {
      var row = [];
      for (var c = 0; c < rows[r].length; c++) {
        var cell = rows[r][c].trim();
        if (!cell) { row.push(0.0); continue; }
        var pf = _parseFloatStrict(cell);
        if (!pf.ok) throw new Error(origin + ": non-numeric SRF value '" + cell + "'");
        row.push(pf.val);
      }
      wl2.push(row[0] * f2);
      data.push(row);
    }
    var outBands = [];
    for (var j = 1; j < rows[0].length; j++) {
      var resp = data.map(function (row) { return j < row.length ? row[j] : 0.0; });
      outBands.push(_buildBand(rows[0][j].trim(), wl2, resp));
    }
    return [origin, outBands];
  }

  // --------------------------------------------------------------------------- SVG Renderer
  function _esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function renderSvg(rep, bands, widthArg, heightArg) {
    var width = widthArg || 960, height = heightArg || 420;
    var left = 64, right = 24, top = 92, bottom = 58;
    var pw = width - left - right, ph = height - top - bottom;
    var xs = [];
    for (var bi = 0; bi < bands.length; bi++) {
      xs.push(bands[bi].wavelength[0], bands[bi].wavelength[bands[bi].wavelength.length - 1]);
    }
    for (var si = 0; si < rep.support.length; si++) xs.push(rep.support[si][0], rep.support[si][1]);
    var lo = arrMin(xs), hi = arrMax(xs);
    var span = (hi - lo) || 500;
    lo -= 0.02 * span;
    hi += 0.02 * span;
    function X(x) { return left + (Math.min(Math.max(x, lo), hi) - lo) / (hi - lo) * pw; }
    function Y(y) { return top + ph * (1 - y); }
    var P = PALETTE;
    var o = [
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + width + ' ' + height +
      '" width="' + width + '" height="' + height + '" font-family="' + FONT +
      '" font-size="11" fill="' + P.ink + '">',
      '<rect width="' + width + '" height="' + height + '" fill="#FFFFFF"/>',
      '<text x="' + left + '" y="24" font-size="14" font-weight="bold">' + _esc(rep.sensor) +
      ' SRF over valid source support</text><text x="' + left + '" y="42" fill="' + P.muted + '">' +
      _esc(rep.origin) + ' \u00b7 overall ' + rep.verdict + '</text>'
    ];
    var cursor = lo;
    var supWithEnd = rep.support.concat([[hi, hi]]);
    for (var gi = 0; gi < supWithEnd.length; gi++) {
      var a = supWithEnd[gi][0], b = supWithEnd[gi][1];
      if (a > cursor) {
        o.push('<rect x="' + X(cursor).toFixed(1) + '" y="' + top + '" width="' +
          (X(a) - X(cursor)).toFixed(1) + '" height="' + ph + '" fill="' + P.gap + '"/>');
      }
      cursor = Math.max(cursor, b);
    }
    var steps = [10, 20, 50, 100, 200, 250, 500, 1000, 2000];
    var step = 2000;
    for (var st = 0; st < steps.length; st++) { if ((hi - lo) / steps[st] <= 9) { step = steps[st]; break; } }
    for (var t = (Math.floor(lo / step) + 1) * step; t < Math.floor(hi); t += step) {
      o.push('<line x1="' + X(t).toFixed(1) + '" x2="' + X(t).toFixed(1) + '" y1="' + top +
        '" y2="' + (top + ph) + '" stroke="' + P.grid + '" stroke-width="0.6"/>' +
        '<text x="' + X(t).toFixed(1) + '" y="' + (top + ph + 18) + '" text-anchor="middle">' + t + '</text>');
    }
    for (var sr = 0; sr < rep.source.length; sr++) {
      var sc = rep.source[sr][0], ok = rep.source[sr][1];
      o.push('<line x1="' + X(sc).toFixed(1) + '" x2="' + X(sc).toFixed(1) + '" y1="' + (top - 14) +
        '" y2="' + (top - 4) + '" stroke="' + (ok ? P.valid : P.FAIL) + '" stroke-width="' + (ok ? 0.7 : 1.2) + '"/>');
    }
    for (var sp = 0; sp < rep.support.length; sp++) {
      var sa = rep.support[sp][0], sb = rep.support[sp][1];
      o.push('<rect x="' + X(sa).toFixed(1) + '" y="' + (top + ph + 3) + '" width="' +
        Math.max(X(sb) - X(sa), 0.8).toFixed(1) + '" height="4" fill="' + P.support + '"/>');
    }
    var verdictMap = {};
    for (var vm = 0; vm < rep.bands.length; vm++) verdictMap[rep.bands[vm].name] = rep.bands[vm].verdict;
    for (var bj = 0; bj < bands.length; bj++) {
      var band = bands[bj];
      var col = P[verdictMap[band.name] || PASS];
      var pts = [];
      var peakIdx = 0;
      for (var pi = 0; pi < band.wavelength.length; pi++) {
        pts.push(X(band.wavelength[pi]).toFixed(1) + "," + Y(band.response[pi]).toFixed(1));
        if (band.response[pi] > band.response[peakIdx]) peakIdx = pi;
      }
      var ptsStr = pts.join(" ");
      o.push('<polygon points="' + X(band.wavelength[0]).toFixed(1) + "," + Y(0).toFixed(1) + " " + ptsStr + " " +
        X(band.wavelength[band.wavelength.length - 1]).toFixed(1) + "," + Y(0).toFixed(1) +
        '" fill="' + col + '" fill-opacity="0.14"/><polyline points="' + ptsStr +
        '" fill="none" stroke="' + col + '" stroke-width="1.2" stroke-linejoin="round"/>');
      if (bands.length <= 40) {
        o.push('<text x="' + X(band.wavelength[peakIdx]).toFixed(1) + '" y="' + (Y(1) - 5).toFixed(1) +
          '" text-anchor="middle" font-size="9" fill="' + col + '">' + _esc(band.name) + '</text>');
      }
    }
    o.push('<path d="M' + left + ' ' + top + ' V' + (top + ph) + ' H' + (left + pw) +
      '" fill="none" stroke="' + P.ink + '" stroke-width="0.8"/>');
    var yticks = [0, 0.5, 1];
    for (var yt = 0; yt < yticks.length; yt++) {
      o.push('<text x="' + (left - 6) + '" y="' + (Y(yticks[yt]) + 4).toFixed(1) + '" text-anchor="end">' + yticks[yt] + '</text>');
    }
    o.push('<text x="' + (left + pw / 2) + '" y="' + (height - 12) + '" text-anchor="middle">Wavelength (nm)</text>');
    o.push('<text transform="translate(20 ' + (top + ph / 2) + ') rotate(-90)" text-anchor="middle">Relative response</text>');
    o.push('<text x="' + (left - 6) + '" y="' + (top - 5) + '" text-anchor="end" font-size="9" fill="' + P.muted + '">source</text>');
    var legend = [["PASS", P.PASS], ["WARN", P.WARN], ["FAIL", P.FAIL], ["valid support", P.support], ["no valid input", P.gap]];
    var lx = width - right;
    for (var lg = 0; lg < legend.length; lg++) lx -= 24 + 6.2 * legend[lg][0].length;
    for (var li = 0; li < legend.length; li++) {
      o.push('<rect x="' + lx.toFixed(1) + '" y="33" width="10" height="10" fill="' + legend[li][1] + '"/>' +
        '<text x="' + (lx + 14).toFixed(1) + '" y="42">' + legend[li][0] + '</text>');
      lx += 24 + 6.2 * legend[li][0].length;
    }
    o.push("</svg>");
    return o.join("\n") + "\n";
  }

  var api = {
    PASS: PASS, WARN: WARN, FAIL: FAIL, INFO: INFO,
    DEFAULT_CFG: DEFAULT_CFG, PALETTE: PALETTE,
    normalizeUnits: normalizeUnits, nmFactor: nmFactor,
    TargetBand: TargetBand,
    checkHeader: checkHeader, localSteps: localSteps, buildSupport: buildSupport,
    measure: measure, decide: decide, audit: audit,
    parseEnviHeader: parseEnviHeader, parseCsv: parseCsv, parseJson: parseJson,
    maskImpact: maskImpact, parseBandSpec: parseBandSpec, loadSourceText: loadSourceText,
    loadSensorFromLibrary: loadSensorFromLibrary, loadSrfText: loadSrfText,
    renderSvg: renderSvg
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.BandDoctor = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

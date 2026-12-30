/**
 * Interactive UI controller for the banddoctor static Space.
 */
(function () {
  "use strict";

  var BD = window.BandDoctor;
  var DATA = window.BANDDOCTOR_DATA;

  var state = {
    origin: "",
    ext: ".hdr",
    customSrf: null, // { name, bands }
    filter: "ALL",
    lastReport: null,
    lastSvg: ""
  };

  var $ = function (id) { return document.getElementById(id); };

  var QUICK_IDS = [
    ["broken/water_gap_edge_truncation.hdr", "Water gap + edge"],
    ["healthy/full_range_nm.hdr", "Healthy 400-2500 nm"],
    ["broken/unit_nm_declared_um_values.hdr", "nm/um mismatch"],
    ["broken/vnir_swir_inversion.hdr", "VNIR/SWIR inversion"],
    ["broken/length_desync.hdr", "Length desync"],
    ["broken/deleted_bands_no_fwhm.csv", "Deleted bands (CSV)"]
  ];

  function pctLost(x) {
    return (x > 0 && x < 0.005) ? "<1%" : Math.round(x * 100) + "%";
  }

  function escHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function populateSelectors() {
    var exSel = $("exampleSelect");
    var healthyOpt = document.createElement("optgroup");
    healthyOpt.label = "Healthy";
    var brokenOpt = document.createElement("optgroup");
    brokenOpt.label = "Broken (fault examples)";
    DATA.examples.forEach(function (ex) {
      var opt = document.createElement("option");
      opt.value = ex.id;
      opt.textContent = ex.id;
      (ex.group === "healthy" ? healthyOpt : brokenOpt).appendChild(opt);
    });
    exSel.appendChild(brokenOpt);
    exSel.appendChild(healthyOpt);

    var chips = $("quickChips");
    QUICK_IDS.forEach(function (pair) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip";
      btn.dataset.example = pair[0];
      btn.textContent = pair[1];
      btn.addEventListener("click", function () { selectExample(pair[0]); });
      chips.appendChild(btn);
    });

    var senSel = $("sensorSelect");
    Object.keys(DATA.sensors.sensors).forEach(function (key) {
      var s = DATA.sensors.sensors[key];
      var opt = document.createElement("option");
      opt.value = key;
      opt.textContent = s.name + " (" + s.bands.length + " bands)";
      senSel.appendChild(opt);
    });
  }

  function selectExample(id) {
    var ex = DATA.examples.find(function (e) { return e.id === id; });
    if (!ex) return;
    $("exampleSelect").value = ex.id;
    $("sourceText").value = ex.text;
    state.origin = ex.id;
    state.ext = ex.ext;
    document.querySelectorAll("#quickChips .chip").forEach(function (c) {
      c.classList.toggle("active", c.dataset.example === ex.id);
    });
    runAudit();
  }

  function currentTarget() {
    if (state.customSrf) return [state.customSrf.name, state.customSrf.bands];
    return BD.loadSensorFromLibrary(DATA.sensors, $("sensorSelect").value);
  }

  function invalidate(message) {
    state.lastReport = null;
    state.lastSvg = "";
    $("errorBox").textContent = message;
    $("errorBox").classList.remove("hidden");
    $("topVerdict").textContent = "INPUT";
    $("topVerdict").className = "badge badge-WARN";
    document.querySelectorAll(".main > :not(#errorBox)").forEach(function (node) { node.hidden = true; });
  }

  function showImpact(impact) {
    $("impactCard").classList.toggle("hidden", !impact);
    if (!impact) return;
    var lines = ["Unavailable (blocked header)"];
    if (impact.comparable) {
      lines = [impact.removed + " newly masked, " + impact.changes.length + " targets changed"];
      impact.changes.forEach(function (row) {
        lines.push(row.name + ": " + row.before + " " + (row.coverage_before * 100).toFixed(2) +
          "% → " + row.after + " " + (row.coverage_after * 100).toFixed(2) + "%");
      });
    }
    $("impactRows").textContent = lines.join("\n");
  }

  function runAudit() {
    var errBox = $("errorBox");
    errBox.classList.add("hidden");
    try {
      var t0 = performance.now();
      var parsed = BD.loadSourceText($("sourceText").value, state.ext, state.origin || "<editor>");
      var meta = parsed[0], parseIssues = parsed[1];
      var uOver = $("unitsOverride").value;
      if (uOver) {
        if (meta.units && meta.units.trim().toLowerCase() !== uOver.toLowerCase()) {
          parseIssues = parseIssues.concat([{
            code: "UNITS_OVERRIDE", severity: BD.INFO,
            message: "file declares '" + meta.units + "'; override '" + uOver + "' used",
            blocking: false
          }]);
        }
        meta.units = uOver;
      }
      var badSpec = $("badBandsInput").value.trim();
      if (badSpec) meta.bad_bands = BD.parseBandSpec(badSpec, (meta.wavelength || []).length);

      var cfg = {
        pass_coverage: $("passCov").valueAsNumber,
        fail_coverage: $("failCov").valueAsNumber,
        fail_shift: $("failShift").valueAsNumber
      };
      if (!(0 <= cfg.fail_coverage && cfg.fail_coverage <= cfg.pass_coverage && cfg.pass_coverage <= 1 &&
            0 <= cfg.fail_shift && cfg.fail_shift <= 2)) {
        throw new Error("Require 0 ≤ FAIL ≤ PASS ≤ 1 and a relative shift limit in [0, 2].");
      }
      var tgt = currentTarget();
      var rep = BD.audit(meta, tgt[0], tgt[1], cfg, parseIssues);
      if ($("showImpact").checked && badSpec) {
        var original = Object.assign({}, meta, { bad_bands: [] });
        rep.mask_impact = BD.maskImpact(BD.audit(original, tgt[0], tgt[1], cfg, parseIssues), rep);
      }
      var svg = BD.renderSvg(rep, tgt[1]);
      var elapsed = performance.now() - t0;

      state.lastReport = rep;
      state.lastSvg = svg;
      document.querySelectorAll(".main > :not(#errorBox)").forEach(function (node) { node.hidden = false; });
      showImpact(rep.mask_impact);
      renderAll(rep, elapsed);
    } catch (e) {
      invalidate("Input error: " + (e && e.message ? e.message : String(e)));
    }
  }

  function renderAll(rep, elapsedMs) {
    var topBadge = $("topVerdict");
    topBadge.className = "badge badge-" + rep.verdict;
    topBadge.textContent = rep.verdict;

    $("kpiVerdict").innerHTML = '<span class="badge badge-' + rep.verdict + '" style="font-size:14px;">' + rep.verdict + '</span>';
    $("kpiMode").textContent = rep.mode === "blocked" ? "audit blocked by header" : "support from " + rep.mode;
    $("kpiBands").textContent = rep.n_valid + " / " + rep.n_bands;
    $("kpiUnits").textContent = "units: " + (rep.units || "undeclared");
    $("kpiCounts").textContent = rep.counts.PASS + "P / " + rep.counts.WARN + "W / " + rep.counts.FAIL + "F";
    $("kpiSensor").textContent = rep.sensor;
    $("kpiSupport").textContent = rep.support.length + " interval" + (rep.support.length === 1 ? "" : "s");
    $("kpiTime").textContent = "audited in " + elapsedMs.toFixed(2) + " ms";

    var issuesCard = $("issuesCard");
    var issuesList = $("issuesList");
    if (rep.issues.length) {
      issuesCard.classList.remove("hidden");
      issuesList.innerHTML = rep.issues.map(function (iss) {
        var blockTag = iss.blocking ? ' <span class="badge badge-FAIL" style="font-size:10px;">BLOCKING</span>' : "";
        return '<div class="issue-row sev-' + iss.severity + '">' +
          '<span class="badge badge-' + iss.severity + '">' + iss.severity + '</span>' +
          '<span class="issue-code">' + escHtml(iss.code) + '</span>' +
          '<span>' + escHtml(iss.message) + blockTag + '</span></div>';
      }).join("");
    } else {
      issuesCard.classList.add("hidden");
      issuesList.innerHTML = "";
    }

    $("svgWrap").innerHTML = state.lastSvg;
    if (rep.support.length) {
      var shown = rep.support.slice(0, 6).map(function (iv) {
        return iv[0].toFixed(1) + "-" + iv[1].toFixed(1);
      }).join(", ");
      var more = rep.support.length > 6 ? " (+" + (rep.support.length - 6) + " more)" : "";
      $("supportStrip").textContent = "Valid support (nm): " + shown + more;
    } else {
      $("supportStrip").textContent = "Valid support: none";
    }

    renderTable(rep);
  }

  function renderTable(rep) {
    var rows = rep.bands.filter(function (b) {
      return state.filter === "ALL" || b.verdict === state.filter;
    });
    if (!rows.length) {
      $("bandRows").innerHTML = '<tr><td colspan="7" class="muted-note" style="text-align:center;padding:18px;">No bands match filter ' + state.filter + '.</td></tr>';
      return;
    }
    $("bandRows").innerHTML = rows.map(function (b) {
      var cov = b.coverage === null ? "-" : (b.coverage * 100).toFixed(1) + "%";
      var sh = b.shift === null ? "-" : (b.shift >= 0 ? "+" : "") + b.shift.toFixed(2);
      var gaps = b.gaps.length
        ? b.gaps.slice(0, 2).map(function (g) {
            return Math.round(g.lo) + "-" + Math.round(g.hi) + " (" + pctLost(g.lost) + ")";
          }).join("; ") + (b.gaps.length > 2 ? " +" + (b.gaps.length - 2) : "")
        : (b.reasons.length && b.coverage === null ? escHtml(b.reasons[0]) : "-");
      return "<tr>" +
        "<td><strong>" + escHtml(b.name) + "</strong></td>" +
        '<td class="num">' + b.center.toFixed(1) + "</td>" +
        '<td class="num">' + b.width.toFixed(1) + "</td>" +
        '<td class="num">' + cov + "</td>" +
        '<td class="num">' + sh + "</td>" +
        "<td>" + gaps + "</td>" +
        '<td><span class="badge badge-' + b.verdict + '">' + b.verdict + "</span></td>" +
        "</tr>";
    }).join("");
  }

  function wireDrop(dropEl, inputEl, onFile) {
    inputEl.addEventListener("change", function () {
      if (inputEl.files && inputEl.files[0]) onFile(inputEl.files[0]);
      inputEl.value = "";
    });
    dropEl.addEventListener("dragover", function (e) { e.preventDefault(); dropEl.classList.add("dragover"); });
    dropEl.addEventListener("dragleave", function () { dropEl.classList.remove("dragover"); });
    dropEl.addEventListener("drop", function (e) {
      e.preventDefault();
      dropEl.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files[0]) onFile(e.dataTransfer.files[0]);
    });
  }

  function downloadFile(filename, content, mime) {
    var blob = new Blob([content], { type: mime });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 500);
  }

  function init() {
    populateSelectors();
    $("exampleSelect").addEventListener("change", function () { selectExample(this.value); });
    $("sensorSelect").addEventListener("change", function () {
      state.customSrf = null;
      $("customSrfStatus").classList.add("hidden");
      runAudit();
    });
    ["sourceText", "unitsOverride", "badBandsInput", "showImpact", "passCov", "failCov", "failShift"].forEach(function (id) {
      $(id).addEventListener("input", runAudit);
      $(id).addEventListener("change", runAudit);
    });

    wireDrop($("sourceDrop"), $("sourceFile"), function (file) {
      var reader = new FileReader();
      reader.onload = function () {
        var dot = file.name.lastIndexOf(".");
        state.origin = file.name;
        state.ext = dot >= 0 ? file.name.slice(dot).toLowerCase() : "";
        $("sourceText").value = String(reader.result || "");
        document.querySelectorAll("#quickChips .chip").forEach(function (c) { c.classList.remove("active"); });
        runAudit();
      };
      reader.readAsText(file);
    });

    wireDrop($("srfDrop"), $("srfFile"), function (file) {
      var reader = new FileReader();
      reader.onload = function () {
        try {
          var dot = file.name.lastIndexOf(".");
          var ext = dot >= 0 ? file.name.slice(dot).toLowerCase() : ".csv";
          var loaded = BD.loadSrfText(String(reader.result || ""), ext, null, file.name);
          state.customSrf = { name: loaded[0], bands: loaded[1] };
          var st = $("customSrfStatus");
          st.innerHTML = "Custom SRF active: <strong>" + escHtml(loaded[0]) + "</strong> (" + loaded[1].length +
            ' bands) <button type="button" class="btn" id="clearSrfBtn" style="padding:2px 6px;margin-left:6px;">Reset</button>';
          st.classList.remove("hidden");
          $("clearSrfBtn").addEventListener("click", function () {
            state.customSrf = null;
            st.classList.add("hidden");
            runAudit();
          });
          runAudit();
        } catch (e) {
          invalidate("SRF error: " + e.message);
        }
      };
      reader.readAsText(file);
    });

    document.querySelectorAll("#filterBtns button").forEach(function (btn) {
      btn.addEventListener("click", function () {
        state.filter = btn.dataset.filter;
        document.querySelectorAll("#filterBtns button").forEach(function (b) {
          b.classList.toggle("active", b === btn);
        });
        if (state.lastReport) renderTable(state.lastReport);
      });
    });

    $("btnDownloadSvg").addEventListener("click", function () {
      if (state.lastSvg) downloadFile("banddoctor_diagnostic.svg", state.lastSvg, "image/svg+xml");
    });
    $("btnDownloadJson").addEventListener("click", function () {
      if (state.lastReport) downloadFile("banddoctor_report.json", JSON.stringify(state.lastReport, null, 2), "application/json");
    });
    $("btnCopyJson").addEventListener("click", function () {
      if (!state.lastReport || !navigator.clipboard) return;
      navigator.clipboard.writeText(JSON.stringify(state.lastReport, null, 2));
      var btn = $("btnCopyJson");
      btn.textContent = "Copied";
      setTimeout(function () { btn.textContent = "Copy JSON"; }, 1200);
    });

    selectExample("broken/water_gap_edge_truncation.hdr");
  }

  init();
})();

/* Vanilla JavaScript + inline SVG weather figure for the grower dashboard preview.
 * No external dependencies. Pure rendering functions are also usable from Node
 * at preview build time to server-render the default state.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.WeatherFigure = factory();
  }
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  var MONTHS = [
    { n: 4, name: 'April', short: 'Apr' },
    { n: 5, name: 'May', short: 'May' },
    { n: 6, name: 'June', short: 'Jun' },
    { n: 7, name: 'July', short: 'Jul' },
    { n: 8, name: 'August', short: 'Aug' },
    { n: 9, name: 'September', short: 'Sep' }
  ];
  var METRICS = [
    { key: 'precip_mm', label: 'Rainfall', unit: 'mm', spokenUnit: 'millimetres', digits: 1 },
    { key: 'mean_tmax_c', label: 'Mean daily max', unit: '°C', spokenUnit: 'degrees Celsius', digits: 2 },
    { key: 'mean_tmin_c', label: 'Mean daily min', unit: '°C', spokenUnit: 'degrees Celsius', digits: 2 },
    { key: 'gdd_base10', label: 'GDD (base 10 °C)', unit: 'degree-days', spokenUnit: 'growing degree-days', digits: 1 }
  ];

  var CHART = {
    W: 980,
    H: 604,
    X0: 76,
    X1: 894,
    TOP_Y0: 38,
    TOP_Y1: 306,
    BOT_Y0: 368,
    BOT_Y1: 534,
    PRECIP_MAX: 300,
    TEMP_MIN: -5,
    TEMP_MAX: 35,
    GDD_MAX: 500,
    PRECIP_TICKS: [0, 100, 200, 300],
    TEMP_TICKS: [-5, 0, 10, 20, 30],
    GDD_TICKS: [0, 100, 200, 300, 400, 500],
    BAR_W: 24,
    BAR_GAP: 6
  };
  var SLOT = (CHART.X1 - CHART.X0) / MONTHS.length;

  function esc(value) {
    return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }

  function num(value, digits) {
    if (value === null || value === undefined || value === '' || !isFinite(Number(value))) return '—';
    return Number(value).toFixed(digits);
  }

  function monthByNumber(month) {
    return MONTHS.filter(function (m) { return m.n === Number(month); })[0] || null;
  }

  function monthName(month) {
    var m = monthByNumber(month);
    return m ? m.name : String(month);
  }

  function getGroup(data, seriesId) {
    var groups = data.groups || [];
    return groups.filter(function (g) { return g.id === seriesId; })[0] || groups[0];
  }

  function rowsByMonth(group, year) {
    var rows = (group.monthly && group.monthly[String(year)]) || [];
    var map = {};
    rows.forEach(function (row) { map[Number(row.month)] = row; });
    return map;
  }

  function slotLeft(index) {
    return CHART.X0 + index * SLOT;
  }

  function slotCenter(index) {
    return CHART.X0 + (index + 0.5) * SLOT;
  }

  function yPos(value, y0, y1, minValue, maxValue) {
    var v = Number(value);
    if (!isFinite(v)) v = minValue;
    v = Math.max(minValue, Math.min(maxValue, v));
    return y1 - ((v - minValue) / (maxValue - minValue)) * (y1 - y0);
  }

  function pathD(points) {
    return points.map(function (p, i) {
      return (i === 0 ? 'M' : 'L') + ' ' + p.x.toFixed(1) + ' ' + p.y.toFixed(1);
    }).join(' ');
  }

  function tempPoints(rows, y0, y1, field) {
    var pts = [];
    MONTHS.forEach(function (m, idx) {
      var rec = rows[m.n];
      if (!rec || rec[field] === null || rec[field] === undefined) return;
      pts.push({
        month: m.n,
        x: slotCenter(idx),
        y: yPos(rec[field], y0, y1, CHART.TEMP_MIN, CHART.TEMP_MAX)
      });
    });
    return pts;
  }

  function diamondPoints(cx, cy, r) {
    return [cx + ',' + (cy - r), (cx + r) + ',' + cy, cx + ',' + (cy + r), (cx - r) + ',' + cy].join(' ');
  }

  function recordDescription(record, year) {
    if (!record) return year + ': no data';
    return year + ': rainfall ' + num(record.precip_mm, 1) + ' millimetres, mean daily maximum temperature ' +
      num(record.mean_tmax_c, 2) + ' degrees Celsius, mean daily minimum temperature ' +
      num(record.mean_tmin_c, 2) + ' degrees Celsius, growing degree-days ' +
      num(record.gdd_base10, 1);
  }

  function seriesTitle(group) {
    return 'Series ' + group.id + ' — ' + group.fieldCount + (group.fieldCount === 1 ? ' field' : ' fields');
  }

  function chartSvg(data, state) {
    var group = getGroup(data, state.series);
    var primaryRows = rowsByMonth(group, state.primary);
    var compareRows = state.compare ? rowsByMonth(group, state.compare) : null;
    var selected = Number(state.month);
    var parts = [];
    var yearPhrase = state.compare ? state.primary + ' compared with ' + state.compare : String(state.primary);
    var title = 'Series ' + group.id + ' weather for ' + yearPhrase + ', April to September';
    var desc = 'Two aligned monthly panels with a shared April to September month axis. The top panel shows monthly rainfall as bars in millimetres on the left axis, and monthly mean daily maximum and minimum temperature as lines in degrees Celsius on the right axis. Maximum temperature uses circular markers and minimum temperature uses diamond markers. The lower panel shows monthly growing degree-days, base 10 degrees Celsius, as bars in degree-days. ' +
      (state.compare
        ? state.primary + ' is shown with solid bars, solid lines and filled markers; ' + state.compare + ' is shown with outlined bars, dashed lines and hollow markers. '
        : 'Only ' + state.primary + ' is shown. ') +
      'Use the month buttons, month readout and monthly table for exact values without hovering.';

    parts.push('<title id="weather-chart-title">' + esc(title) + '</title>');
    parts.push('<desc id="weather-chart-desc">' + esc(desc) + '</desc>');
    parts.push('<g aria-hidden="true">');

    // Selected-month band is drawn behind both panels.
    var selIdx = MONTHS.map(function (m) { return m.n; }).indexOf(selected);
    if (selIdx >= 0) {
      parts.push('<rect class="month-highlight" x="' + (slotLeft(selIdx) + 5).toFixed(1) + '" y="' + (CHART.TOP_Y0 - 4) +
        '" width="' + (SLOT - 10).toFixed(1) + '" height="' + (CHART.BOT_Y1 - CHART.TOP_Y0 + 8) + '" rx="8"/>');
    }

    // Axis titles / units.
    parts.push('<text class="axis-title axis-rain" x="' + CHART.X0 + '" y="21">Rainfall (mm, left axis)</text>');
    parts.push('<text class="axis-title axis-temp" x="' + CHART.X1 + '" y="21" text-anchor="end">Mean daily temperature (°C, right axis)</text>');
    parts.push('<text class="axis-title axis-gdd" x="' + CHART.X0 + '" y="' + (CHART.BOT_Y0 - 16) + '">Growing degree-days — monthly sum (degree-days, base 10 °C)</text>');

    // Top panel gridlines and left rainfall ticks.
    CHART.PRECIP_TICKS.forEach(function (tick) {
      var y = yPos(tick, CHART.TOP_Y0, CHART.TOP_Y1, 0, CHART.PRECIP_MAX);
      parts.push('<line class="grid-line" x1="' + CHART.X0 + '" y1="' + y.toFixed(1) + '" x2="' + CHART.X1 + '" y2="' + y.toFixed(1) + '"/>');
      parts.push('<text class="tick-label" x="' + (CHART.X0 - 9) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end">' + tick + '</text>');
    });
    // Right temperature ticks (same panel, independent scale; no extra gridlines).
    CHART.TEMP_TICKS.forEach(function (tick) {
      var y = yPos(tick, CHART.TOP_Y0, CHART.TOP_Y1, CHART.TEMP_MIN, CHART.TEMP_MAX);
      parts.push('<line class="tick-mark" x1="' + CHART.X1 + '" y1="' + y.toFixed(1) + '" x2="' + (CHART.X1 + 5) + '" y2="' + y.toFixed(1) + '"/>');
      parts.push('<text class="tick-label" x="' + (CHART.X1 + 9) + '" y="' + (y + 4).toFixed(1) + '">' + tick + '</text>');
    });

    // Lower panel gridlines and GDD ticks.
    CHART.GDD_TICKS.forEach(function (tick) {
      var y = yPos(tick, CHART.BOT_Y0, CHART.BOT_Y1, 0, CHART.GDD_MAX);
      parts.push('<line class="grid-line" x1="' + CHART.X0 + '" y1="' + y.toFixed(1) + '" x2="' + CHART.X1 + '" y2="' + y.toFixed(1) + '"/>');
      parts.push('<text class="tick-label" x="' + (CHART.X0 - 9) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end">' + tick + '</text>');
    });

    // Faint month boundaries in both panels.
    for (var b = 1; b < MONTHS.length; b += 1) {
      var bx = slotLeft(b).toFixed(1);
      parts.push('<line class="grid-line month-boundary" x1="' + bx + '" y1="' + CHART.TOP_Y0 + '" x2="' + bx + '" y2="' + CHART.TOP_Y1 + '"/>');
      parts.push('<line class="grid-line month-boundary" x1="' + bx + '" y1="' + CHART.BOT_Y0 + '" x2="' + bx + '" y2="' + CHART.BOT_Y1 + '"/>');
    }

    // Rainfall bars (top panel).
    MONTHS.forEach(function (m, idx) {
      var cx = slotCenter(idx);
      var recP = primaryRows[m.n];
      var recC = compareRows ? compareRows[m.n] : null;
      var primaryX = state.compare ? cx - (CHART.BAR_W + CHART.BAR_GAP / 2) : cx - CHART.BAR_W / 2;
      var compareX = cx + CHART.BAR_GAP / 2;
      if (recP && recP.precip_mm !== null && recP.precip_mm !== undefined) {
        var yP = yPos(recP.precip_mm, CHART.TOP_Y0, CHART.TOP_Y1, 0, CHART.PRECIP_MAX);
        parts.push('<rect class="bar bar-primary rain" x="' + primaryX.toFixed(1) + '" y="' + yP.toFixed(1) +
          '" width="' + CHART.BAR_W + '" height="' + Math.max(CHART.TOP_Y1 - yP, 0.8).toFixed(1) + '" rx="2.5"/>');
      }
      if (recC && recC.precip_mm !== null && recC.precip_mm !== undefined) {
        var yC = yPos(recC.precip_mm, CHART.TOP_Y0, CHART.TOP_Y1, 0, CHART.PRECIP_MAX);
        parts.push('<rect class="bar bar-compare rain" x="' + compareX.toFixed(1) + '" y="' + yC.toFixed(1) +
          '" width="' + CHART.BAR_W + '" height="' + Math.max(CHART.TOP_Y1 - yC, 0.8).toFixed(1) + '" rx="2.5"/>');
      }
    });

    // Mean daily maximum and minimum temperature lines (top panel, right axis).
    // Circular markers = Tmax; diamond markers = Tmin. Shape and line style
    // carry the meaning alongside colour.
    var primaryGroups = [
      { role: 'primary', metric: 'tmax', shape: 'circle', pts: tempPoints(primaryRows, CHART.TOP_Y0, CHART.TOP_Y1, 'mean_tmax_c') },
      { role: 'primary', metric: 'tmin', shape: 'diamond', pts: tempPoints(primaryRows, CHART.TOP_Y0, CHART.TOP_Y1, 'mean_tmin_c') }
    ].filter(function (pg) { return pg.pts.length > 0; });
    var compareGroups = compareRows ? [
      { role: 'compare', metric: 'tmax', shape: 'circle', pts: tempPoints(compareRows, CHART.TOP_Y0, CHART.TOP_Y1, 'mean_tmax_c') },
      { role: 'compare', metric: 'tmin', shape: 'diamond', pts: tempPoints(compareRows, CHART.TOP_Y0, CHART.TOP_Y1, 'mean_tmin_c') }
    ].filter(function (pg) { return pg.pts.length > 0; }) : [];

    // Draw the selected year first with a white halo, then overlay the dashed
    // comparison line so overlapping years remain visible. Comparison markers
    // are drawn larger and underneath primary markers for the same reason.
    primaryGroups.forEach(function (pg) {
      var d = pathD(pg.pts);
      parts.push('<path class="temp-underlay" d="' + d + '"/>');
      parts.push('<path class="temp-line ' + pg.role + ' ' + pg.metric + '" d="' + d + '"/>');
    });
    compareGroups.forEach(function (pg) {
      parts.push('<path class="temp-line ' + pg.role + ' ' + pg.metric + '" d="' + pathD(pg.pts) + '"/>');
    });

    function marker(pg, p) {
      var isSel = p.month === selected;
      var r;
      if (pg.role === 'compare') {
        r = (pg.shape === 'diamond' ? 5.4 : 4.9) + (isSel ? 0.8 : 0);
      } else {
        r = (pg.shape === 'diamond' ? 3.7 : 3.3) + (isSel ? 0.9 : 0);
      }
      var cls = 'temp-point ' + pg.role + ' ' + pg.metric + (isSel ? ' is-selected' : '');
      if (pg.shape === 'diamond') {
        return '<polygon class="' + cls + '" points="' + diamondPoints(p.x, p.y, r) + '"/>';
      }
      return '<circle class="' + cls + '" cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="' + r.toFixed(1) + '"/>';
    }

    compareGroups.forEach(function (pg) {
      pg.pts.forEach(function (p) { parts.push(marker(pg, p)); });
    });
    primaryGroups.forEach(function (pg) {
      pg.pts.forEach(function (p) { parts.push(marker(pg, p)); });
    });

    // GDD bars (lower panel).
    MONTHS.forEach(function (m, idx) {
      var cx = slotCenter(idx);
      var recP = primaryRows[m.n];
      var recC = compareRows ? compareRows[m.n] : null;
      var primaryX = state.compare ? cx - (CHART.BAR_W + CHART.BAR_GAP / 2) : cx - CHART.BAR_W / 2;
      var compareX = cx + CHART.BAR_GAP / 2;
      if (recP && recP.gdd_base10 !== null && recP.gdd_base10 !== undefined) {
        var yP = yPos(recP.gdd_base10, CHART.BOT_Y0, CHART.BOT_Y1, 0, CHART.GDD_MAX);
        parts.push('<rect class="bar bar-primary gdd" x="' + primaryX.toFixed(1) + '" y="' + yP.toFixed(1) +
          '" width="' + CHART.BAR_W + '" height="' + Math.max(CHART.BOT_Y1 - yP, 0.8).toFixed(1) + '" rx="2.5"/>');
      }
      if (recC && recC.gdd_base10 !== null && recC.gdd_base10 !== undefined) {
        var yC = yPos(recC.gdd_base10, CHART.BOT_Y0, CHART.BOT_Y1, 0, CHART.GDD_MAX);
        parts.push('<rect class="bar bar-compare gdd" x="' + compareX.toFixed(1) + '" y="' + yC.toFixed(1) +
          '" width="' + CHART.BAR_W + '" height="' + Math.max(CHART.BOT_Y1 - yC, 0.8).toFixed(1) + '" rx="2.5"/>');
      }
    });

    // Panel frames.
    parts.push('<rect class="panel-frame" x="' + CHART.X0 + '" y="' + CHART.TOP_Y0 + '" width="' + (CHART.X1 - CHART.X0) +
      '" height="' + (CHART.TOP_Y1 - CHART.TOP_Y0) + '"/>');
    parts.push('<rect class="panel-frame" x="' + CHART.X0 + '" y="' + CHART.BOT_Y0 + '" width="' + (CHART.X1 - CHART.X0) +
      '" height="' + (CHART.BOT_Y1 - CHART.BOT_Y0) + '"/>');

    // Shared month axis labels.
    MONTHS.forEach(function (m, idx) {
      var cx = slotCenter(idx);
      var isSel = m.n === selected;
      parts.push('<text class="month-label' + (isSel ? ' is-selected' : '') + '" x="' + cx.toFixed(1) + '" y="' +
        (CHART.BOT_Y1 + 22) + '" text-anchor="middle">' + m.name + '</text>');
      if (isSel) {
        parts.push('<line class="month-underline" x1="' + (cx - 17).toFixed(1) + '" y1="' + (CHART.BOT_Y1 + 29) +
          '" x2="' + (cx + 17).toFixed(1) + '" y2="' + (CHART.BOT_Y1 + 29) + '"/>');
      }
    });
    parts.push('<text class="axis-title axis-months" x="' + ((CHART.X0 + CHART.X1) / 2).toFixed(1) + '" y="588" text-anchor="middle">Month (April–September)</text>');

    parts.push('</g>');

    // Transparent month hit areas are the only interactive SVG children.
    parts.push('<g class="month-hits" role="group" aria-label="Inspect a month">');
    MONTHS.forEach(function (m, idx) {
      var left = slotLeft(idx);
      var recP = primaryRows[m.n];
      var recC = compareRows ? compareRows[m.n] : null;
      var label = m.name + ' ' + state.primary + ', series ' + group.id + '. ' + recordDescription(recP, state.primary);
      if (state.compare) label += '. ' + recordDescription(recC, state.compare) + ', compared with ' + state.primary;
      label += '. Activate to inspect this month.';
      parts.push('<rect class="month-hit" x="' + (left + 4).toFixed(1) + '" y="' + (CHART.TOP_Y0 - 2) + '" width="' +
        (SLOT - 8).toFixed(1) + '" height="' + (CHART.BOT_Y1 + 30 - CHART.TOP_Y0 + 2) + '" rx="7" data-month="' + m.n +
        '" tabindex="0" role="button" aria-pressed="' + (m.n === selected ? 'true' : 'false') + '" aria-label="' + esc(label) + '"/>');
    });
    parts.push('</g>');

    return parts.join('');
  }

  function tableHtml(data, state) {
    var group = getGroup(data, state.series);
    var primaryRows = rowsByMonth(group, state.primary);
    var compareRows = state.compare ? rowsByMonth(group, state.compare) : null;
    var selected = Number(state.month);
    var caption = 'Monthly weather values for series ' + group.id + ' (' + group.fieldCount +
      (group.fieldCount === 1 ? ' field' : ' fields') + '), ' + state.primary +
      (state.compare ? ' compared with ' + state.compare : '') +
      '; April to September. Rainfall is the monthly total in millimetres; temperature values are monthly mean daily maximum and minimum in degrees Celsius; GDD is the monthly sum in degree-days, base 10 degrees Celsius.';
    var out = [];
    out.push('<caption>' + esc(caption) + '</caption>');
    out.push('<thead>');
    if (state.compare) {
      out.push('<tr><th scope="col" rowspan="2">Month</th>' +
        '<th scope="colgroup" colspan="2">Rainfall (mm)</th>' +
        '<th scope="colgroup" colspan="2">Mean daily max (°C)</th>' +
        '<th scope="colgroup" colspan="2">Mean daily min (°C)</th>' +
        '<th scope="colgroup" colspan="2">GDD (degree-days, base 10 °C)</th></tr>');
      out.push('<tr>' +
        '<th scope="col" class="num">' + state.primary + ' selected</th><th scope="col" class="num">' + state.compare + ' comparison</th>' +
        '<th scope="col" class="num">' + state.primary + ' selected</th><th scope="col" class="num">' + state.compare + ' comparison</th>' +
        '<th scope="col" class="num">' + state.primary + ' selected</th><th scope="col" class="num">' + state.compare + ' comparison</th>' +
        '<th scope="col" class="num">' + state.primary + ' selected</th><th scope="col" class="num">' + state.compare + ' comparison</th></tr>');
    } else {
      out.push('<tr><th scope="col">Month</th><th scope="col" class="num">Rainfall (mm)</th>' +
        '<th scope="col" class="num">Mean daily max (°C)</th><th scope="col" class="num">Mean daily min (°C)</th>' +
        '<th scope="col" class="num">GDD (degree-days, base 10 °C)</th></tr>');
    }
    out.push('</thead><tbody>');
    MONTHS.forEach(function (m) {
      var p = primaryRows[m.n] || {};
      var c = compareRows ? (compareRows[m.n] || {}) : null;
      var rowClass = m.n === selected ? ' class="is-inspected"' : '';
      out.push('<tr' + rowClass + '><th scope="row">' + m.name + '</th>');
      if (c) {
        out.push('<td class="num">' + num(p.precip_mm, 1) + '</td><td class="num">' + num(c.precip_mm, 1) + '</td>');
        out.push('<td class="num">' + num(p.mean_tmax_c, 2) + '</td><td class="num">' + num(c.mean_tmax_c, 2) + '</td>');
        out.push('<td class="num">' + num(p.mean_tmin_c, 2) + '</td><td class="num">' + num(c.mean_tmin_c, 2) + '</td>');
        out.push('<td class="num">' + num(p.gdd_base10, 1) + '</td><td class="num">' + num(c.gdd_base10, 1) + '</td>');
      } else {
        out.push('<td class="num">' + num(p.precip_mm, 1) + '</td>');
        out.push('<td class="num">' + num(p.mean_tmax_c, 2) + '</td>');
        out.push('<td class="num">' + num(p.mean_tmin_c, 2) + '</td>');
        out.push('<td class="num">' + num(p.gdd_base10, 1) + '</td>');
      }
      out.push('</tr>');
    });
    out.push('</tbody>');
    return out.join('');
  }

  function readoutHtml(data, state) {
    var group = getGroup(data, state.series);
    var primaryRows = rowsByMonth(group, state.primary);
    var compareRows = state.compare ? rowsByMonth(group, state.compare) : null;
    var rec = primaryRows[Number(state.month)] || {};
    var cmp = compareRows ? (compareRows[Number(state.month)] || {}) : null;
    var out = [];
    out.push('<div class="readout-head"><strong>' + monthName(state.month) + ' ' + state.primary + '</strong>');
    if (state.compare) out.push('<span class="compare-chip">vs ' + state.compare + '</span>');
    out.push('<span class="readout-series">Series ' + esc(group.id) + ' · ' + group.fieldCount +
      (group.fieldCount === 1 ? ' field' : ' fields') + '</span></div>');
    out.push('<dl class="readout-grid">');
    METRICS.forEach(function (metric) {
      out.push('<div class="readout-item"><dt>' + esc(metric.label) + '</dt><dd>' +
        '<span class="readout-primary">' + num(rec[metric.key], metric.digits) + ' <span class="unit">' + esc(metric.unit) + '</span></span>');
      if (cmp) {
        out.push('<span class="readout-compare">' + state.compare + ': ' + num(cmp[metric.key], metric.digits) + ' ' + esc(metric.unit) + '</span>');
      }
      out.push('</dd></div>');
    });
    out.push('</dl>');
    return out.join('');
  }

  function legendHtml(state) {
    var out = [];
    out.push('<span class="key"><span class="style-key solid" aria-hidden="true"></span>' +
      state.primary + ' (selected year: solid fill, solid line, filled marker)</span>');
    if (state.compare) {
      out.push('<span class="key"><span class="style-key compare" aria-hidden="true"></span>' +
        state.compare + ' (comparison year: outlined bar, dashed line, hollow marker)</span>');
    }
    return out.join('');
  }

  function populateCompareOptions(select, years, primary, compare) {
    var opts = ['<option value="none">No comparison</option>'];
    years.forEach(function (year) {
      if (Number(year) === Number(primary)) return;
      opts.push('<option value="' + year + '">' + year + '</option>');
    });
    select.innerHTML = opts.join('');
    select.value = compare === null || compare === undefined ? 'none' : String(compare);
    if (select.value !== (compare === null || compare === undefined ? 'none' : String(compare))) {
      // The requested comparison was not available; fall back to no comparison.
      select.value = 'none';
    }
  }

  function init(data) {
    if (typeof document === 'undefined') return;
    var byId = function (id) { return document.getElementById(id); };
    var svg = byId('weather-svg');
    var table = byId('monthly-table');
    var readout = byId('month-readout');
    var yearLegend = byId('year-legend');
    var seriesLabel = byId('series-label');
    var seriesFields = byId('series-fields');
    var primarySelect = byId('year-primary');
    var compareSelect = byId('year-compare');
    var monthPicker = byId('month-picker');
    var seriesButtons = Array.prototype.slice.call(document.querySelectorAll('.series-btn'));
    var monthButtons = Array.prototype.slice.call(document.querySelectorAll('.month-btn'));
    var years = (data.availableYears || []).map(Number).sort(function (a, b) { return a - b; });
    var state = {
      series: 'A',
      primary: Number(data.defaultPrimary),
      compare: data.defaultCompare === null || data.defaultCompare === undefined ? null : Number(data.defaultCompare),
      month: 4
    };

    function getMonthButton(month) {
      return monthButtons.filter(function (btn) { return Number(btn.getAttribute('data-month')) === Number(month); })[0];
    }

    function focusMonthButton(month) {
      var btn = getMonthButton(month);
      if (btn) btn.focus();
    }

    function focusMonthHit(month) {
      var hit = svg.querySelector('.month-hit[data-month="' + Number(month) + '"]');
      if (hit) hit.focus();
    }

    function renderAll() {
      var group = getGroup(data, state.series);
      primarySelect.value = String(state.primary);
      populateCompareOptions(compareSelect, years, state.primary, state.compare);
      if (compareSelect.value === 'none' && state.compare !== null) {
        // Defensive: keep state aligned if an option disappeared.
        state.compare = null;
      }
      seriesLabel.textContent = seriesTitle(group) + (group.fieldCount === 1 ? ' shares' : ' share') + ' one daily grid-cell record';
      seriesFields.textContent = 'Fields: ' + (group.fields || []).join(', ');
      seriesButtons.forEach(function (btn) {
        var active = btn.getAttribute('data-series') === state.series;
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      monthButtons.forEach(function (btn) {
        var active = Number(btn.getAttribute('data-month')) === Number(state.month);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      svg.innerHTML = chartSvg(data, state);
      table.innerHTML = tableHtml(data, state);
      readout.innerHTML = readoutHtml(data, state);
      yearLegend.innerHTML = legendHtml(state);
    }

    function setMonth(month, opts) {
      var next = Number(month);
      if (!monthByNumber(next)) return;
      state.month = next;
      renderAll();
      if (opts && opts.focusSvg) focusMonthHit(next);
      if (opts && opts.focusPicker) focusMonthButton(next);
    }

    function moveMonth(delta, absolute, focusTarget, baseMonth) {
      var base = monthByNumber(baseMonth) ? Number(baseMonth) : Number(state.month);
      var idx = MONTHS.map(function (m) { return m.n; }).indexOf(base);
      var nextIdx = idx < 0 ? 0 : idx + delta;
      if (absolute === 'first') nextIdx = 0;
      if (absolute === 'last') nextIdx = MONTHS.length - 1;
      if (nextIdx < 0) nextIdx = MONTHS.length - 1;
      if (nextIdx >= MONTHS.length) nextIdx = 0;
      setMonth(MONTHS[nextIdx].n, focusTarget === 'svg' ? { focusSvg: true } : { focusPicker: true });
    }

    seriesButtons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        state.series = btn.getAttribute('data-series') || 'A';
        renderAll();
      });
    });

    primarySelect.addEventListener('change', function () {
      var nextPrimary = Number(primarySelect.value);
      if (years.indexOf(nextPrimary) < 0) return;
      // When the newly selected primary year was the comparison year, swap
      // the two years so the comparison stays useful instead of disappearing.
      if (state.compare !== null && Number(state.compare) === nextPrimary) {
        state.compare = state.primary;
      }
      state.primary = nextPrimary;
      renderAll();
    });

    compareSelect.addEventListener('change', function () {
      state.compare = compareSelect.value === 'none' ? null : Number(compareSelect.value);
      renderAll();
    });

    monthPicker.addEventListener('click', function (event) {
      var btn = event.target.closest ? event.target.closest('.month-btn') : null;
      if (!btn) return;
      setMonth(Number(btn.getAttribute('data-month')), {});
    });

    monthPicker.addEventListener('keydown', function (event) {
      var pickerBtn = event.target.closest ? event.target.closest('.month-btn') : null;
      var baseMonth = pickerBtn ? Number(pickerBtn.getAttribute('data-month')) : state.month;
      if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
        event.preventDefault();
        moveMonth(1, null, 'picker', baseMonth);
      } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
        event.preventDefault();
        moveMonth(-1, null, 'picker', baseMonth);
      } else if (event.key === 'Home') {
        event.preventDefault();
        moveMonth(0, 'first', 'picker', baseMonth);
      } else if (event.key === 'End') {
        event.preventDefault();
        moveMonth(0, 'last', 'picker', baseMonth);
      }
    });

    function closestMonthHit(target) {
      var node = target;
      while (node && node !== svg) {
        if (node.classList && node.classList.contains('month-hit')) return node;
        node = node.parentNode;
      }
      return null;
    }

    svg.addEventListener('click', function (event) {
      var hit = closestMonthHit(event.target);
      if (!hit) return;
      setMonth(Number(hit.getAttribute('data-month')), {});
    });

    svg.addEventListener('keydown', function (event) {
      var hit = closestMonthHit(event.target);
      if (!hit) return;
      var hitMonth = Number(hit.getAttribute('data-month'));
      if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
        event.preventDefault();
        setMonth(hitMonth, { focusSvg: true });
      } else if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
        event.preventDefault();
        moveMonth(1, null, 'svg', hitMonth);
      } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
        event.preventDefault();
        moveMonth(-1, null, 'svg', hitMonth);
      } else if (event.key === 'Home') {
        event.preventDefault();
        moveMonth(0, 'first', 'svg', hitMonth);
      } else if (event.key === 'End') {
        event.preventDefault();
        moveMonth(0, 'last', 'svg', hitMonth);
      }
    });

    renderAll();

    function setSeries(seriesId) {
      if (!seriesId) return false;
      var found = null;
      (data.groups || []).forEach(function (group) {
        if (group.id === seriesId) found = group;
      });
      if (!found) return false;
      state.series = seriesId;
      renderAll();
      return true;
    }

    function getState() {
      return { series: state.series, primary: state.primary, compare: state.compare, month: state.month };
    }

    return { setSeries: setSeries, getState: getState };
  }

  return {
    MONTHS: MONTHS,
    CHART: CHART,
    chartSvg: chartSvg,
    tableHtml: tableHtml,
    readoutHtml: readoutHtml,
    legendHtml: legendHtml,
    populateCompareOptions: populateCompareOptions,
    init: init
  };
}));

const COLORS = ['blue', 'black', 'aqua', 'red', 'darkblue', 'darkred'];
    const LABEL_COLORS = {
      'short exhalation': '#f57c00',
      'no plateau': '#1976d2',
      'bad start / high BEV': '#455a64',
      'cough in first second': '#d32f2f',
      'cough after first second': '#ef5350',
      'suspected cough in first second': '#ff7043',
      'suspected cough after first second': '#ff8a65',
      'air leak': '#388e3c',
      'suspected air leak': '#66bb6a',
      'flow plateau': '#1e88e5',
      'glottic closure': '#6a1b9a',
      'suspected mouthpiece obstruction': '#5d4037',
      'inspiration during expiration': '#00838f',
      'sputum vibration': '#ef6c00',
      'variable flow': '#7b1fa2',
      'possible bronchospasm': '#ad1457',
      'missing curve': '#000000',
      'invalid metric relation: FEV1 > FVC': '#b71c1c',
      'low PEF relative to FEV1': '#1565c0'
    };
    const chartConfig = { width: 820, height: 460, margin: { top: 22, right: 200, bottom: 50, left: 60 } };
    let session = null;
    let qcReport = null;

    document.getElementById('btn-run').addEventListener('click', runQCFromInput);
    document.getElementById('btn-clear').addEventListener('click', clearAll);
    document.getElementById('btn-export').addEventListener('click', exportQCJson);
    document.getElementById('trial-filter').addEventListener('change', () => { renderAll(); renderSummary(); renderTrialTable(); });

    function getConfig() {
      const mode = document.getElementById('standard-mode').value;
      let sgWindow = Number(document.getElementById('sg-window').value) || 7;
      if (sgWindow % 2 === 0) sgWindow += 1;
      return {
        mode,
        age: Number(document.getElementById('age').value) || 0,
        minFetUnder10: 3.0,
        minFetAge10Plus: 6.0,
        maxFet: 15.0,
        plateauWindowSec: 1.0,
        plateauMaxDeltaL: Number(document.getElementById('plateau-delta').value) || 0.025,
        bevPercentLimit: 0.05,
        bevAbsoluteLimit: mode === 'ATS_ERS_2019' ? 0.100 : 0.150,
        repeatabilityLimitL: Number(document.getElementById('repeat-limit').value) || 0.150,
        minAcceptableTrials: Number(document.getElementById('min-trials').value) || 3,
        offsetStep: Number(document.getElementById('offset-step').value) || 0.75,
        passLevel: document.getElementById('pass-level').value,
        smoothing: {
          enabled: document.getElementById('smoothing-enabled').value === 'true',
          method: 'savitzky-golay',
          windowLength: sgWindow,
          polyOrder: Number(document.getElementById('sg-poly').value) || 2
        }
      };
    }

    function runQCFromInput() {
      const raw = document.getElementById('raw-input').value.trim();
      if (!raw) { alert('Hãy dán raw data trước.'); return; }
      const config = getConfig();
      const groups = parseRawGroups(raw);
      if (groups.length < 2) { alert('Không parse được dữ liệu. Kiểm tra format n,x@y,x@y,...'); return; }
      session = buildSession(groups, config.age);
      qcReport = runSpirometryQualityControl(session, config);
      updateTrialFilterOptions();
      renderAll();
      renderSummary();
      renderTrialTable();
    }

    function clearAll() {
      session = null; qcReport = null;
      document.getElementById('raw-input').value = '';
      document.getElementById('flow-volume-chart').innerHTML = '';
      document.getElementById('volume-time-chart').innerHTML = '';
      document.getElementById('summary').textContent = 'Chưa có dữ liệu. Dán raw data rồi bấm Run QC v2.';
      document.getElementById('trial-table').innerHTML = '';
      updateTrialFilterOptions();
    }

    function parseRawGroups(raw) {
      const tokens = raw.replace(/\n/g, ',').split(',').map(x => x.trim()).filter(x => x !== '' && x !== '---');
      const groups = [];
      let i = 0;
      while (i < tokens.length) {
        const n = parseInt(tokens[i], 10);
        if (Number.isNaN(n)) { i++; continue; }
        const points = [];
        let consumed = 0;
        let j = i + 1;
        while (j < tokens.length && consumed < n) {
          const token = tokens[j];
          if (!token.includes('@')) break;
          const [rawX, rawY] = token.split('@').map(Number);
          if (!Number.isNaN(rawX) && !Number.isNaN(rawY)) points.push({ x: rawX / 100, y: rawY / 100, sampleIndex: consumed });
          consumed++; j++;
        }
        if (points.length > 0) groups.push({ count: n, points });
        i = j;
      }
      return groups;
    }

    function buildSession(groups, age) {
      const splitIndex = Math.floor(groups.length / 2);
      const fvGroups = groups.slice(0, splitIndex);
      const vtGroups = groups.slice(splitIndex);
      const trialCount = Math.max(fvGroups.length, vtGroups.length);
      const trials = [];
      for (let i = 0; i < trialCount; i++) {
        const fv = fvGroups[i] ? fvGroups[i].points.map((p, idx) => ({ sampleIndex: idx, volume: p.x, flow: p.y })) : [];
        const vt = vtGroups[i] ? vtGroups[i].points.map((p, idx) => ({ sampleIndex: idx, time: p.x, volume: p.y })) : [];
        trials.push({ index: i, flowVolumeRaw: fv, volumeTimeRaw: vt });
      }
      return { patient: { age }, trials };
    }

    function cleanFlowVolume(points) {
      return (points || []).filter(p => Number.isFinite(p.volume) && Number.isFinite(p.flow)).map((p, idx) => ({ ...p, sampleIndex: idx }));
    }

    function cleanVolumeTime(points) {
      const sorted = (points || []).filter(p => Number.isFinite(p.time) && Number.isFinite(p.volume)).sort((a, b) => a.time - b.time);
      const out = [];
      for (const p of sorted) {
        if (!out.length || Math.abs(out[out.length - 1].time - p.time) > 1e-9) out.push({ ...p, sampleIndex: out.length });
      }
      return out;
    }

    function preprocessTrial(trial, config) {
      const fvRaw = cleanFlowVolume(trial.flowVolumeRaw);
      const vtRaw = cleanVolumeTime(trial.volumeTimeRaw);
      const fvSmooth = config.smoothing.enabled ? smoothFlowVolumeSavitzkyGolay(fvRaw, config.smoothing) : fvRaw.map(p => ({ ...p, flowSmooth: p.flow }));
      const vtSmooth = config.smoothing.enabled ? smoothVolumeTimeSavitzkyGolay(vtRaw, config.smoothing) : vtRaw.map(p => ({ ...p, volumeSmooth: p.volume, dVolumeDt: null }));
      return { index: trial.index, flowVolumeRaw: fvRaw, volumeTimeRaw: vtRaw, flowVolumeSmooth: fvSmooth, volumeTimeSmooth: vtSmooth };
    }

    function smoothFlowVolumeSavitzkyGolay(points, options) {
      const x = points.map((_, idx) => idx);
      const y = points.map(p => p.flow);
      const fit = savitzkyGolay(x, y, options.windowLength, options.polyOrder);
      return points.map((p, i) => ({ ...p, flowSmooth: fit.smooth[i], dFlowDIndex: fit.deriv[i] }));
    }

    function smoothVolumeTimeSavitzkyGolay(points, options) {
      const x = points.map(p => p.time);
      const y = points.map(p => p.volume);
      const fit = savitzkyGolay(x, y, options.windowLength, options.polyOrder);
      return points.map((p, i) => ({ ...p, volumeSmooth: fit.smooth[i], dVolumeDt: fit.deriv[i] }));
    }

    function savitzkyGolay(x, y, windowLength, polyOrder) {
      const n = y.length;
      if (n === 0) return { smooth: [], deriv: [] };
      let w = Math.min(windowLength, n % 2 === 1 ? n : n - 1);
      if (w < polyOrder + 2) w = Math.min(n, polyOrder + 2);
      if (w % 2 === 0) w -= 1;
      if (w < 3) return { smooth: [...y], deriv: new Array(n).fill(0) };
      const half = Math.floor(w / 2);
      const smooth = [];
      const deriv = [];
      for (let i = 0; i < n; i++) {
        let start = Math.max(0, i - half);
        let end = Math.min(n - 1, i + half);
        while (end - start + 1 < w) {
          if (start > 0) start--; else if (end < n - 1) end++; else break;
        }
        const xs = [];
        const ys = [];
        const center = x[i];
        for (let j = start; j <= end; j++) { xs.push(x[j] - center); ys.push(y[j]); }
        const coeff = polynomialLeastSquares(xs, ys, Math.min(polyOrder, xs.length - 1));
        smooth.push(coeff[0] ?? y[i]);
        deriv.push(coeff[1] ?? 0);
      }
      return { smooth, deriv };
    }

    function polynomialLeastSquares(xs, ys, order) {
      const m = order + 1;
      const A = Array.from({ length: m }, () => new Array(m).fill(0));
      const b = new Array(m).fill(0);
      for (let r = 0; r < m; r++) {
        for (let c = 0; c < m; c++) A[r][c] = xs.reduce((s, x) => s + Math.pow(x, r + c), 0);
        b[r] = xs.reduce((s, x, i) => s + ys[i] * Math.pow(x, r), 0);
      }
      return solveLinearSystem(A, b) || new Array(m).fill(0);
    }

    function solveLinearSystem(A, b) {
      const n = b.length;
      const M = A.map((row, i) => [...row, b[i]]);
      for (let i = 0; i < n; i++) {
        let maxRow = i;
        for (let k = i + 1; k < n; k++) if (Math.abs(M[k][i]) > Math.abs(M[maxRow][i])) maxRow = k;
        [M[i], M[maxRow]] = [M[maxRow], M[i]];
        const pivot = M[i][i];
        if (Math.abs(pivot) < 1e-12) return null;
        for (let j = i; j <= n; j++) M[i][j] /= pivot;
        for (let k = 0; k < n; k++) {
          if (k === i) continue;
          const factor = M[k][i];
          for (let j = i; j <= n; j++) M[k][j] -= factor * M[i][j];
        }
      }
      return M.map(row => row[n]);
    }

    function computeTrialMetrics(trial, config) {
      const fvRaw = trial.flowVolumeRaw || [];
      const vtRaw = trial.volumeTimeRaw || [];
      const vtSmooth = trial.volumeTimeSmooth || [];
      const fvcFromVT = vtRaw.length ? Math.max(...vtRaw.map(p => p.volume)) : null;
      const fvcFromFV = fvRaw.length ? Math.max(...fvRaw.map(p => p.volume)) : null;
      const fvc = fvcFromVT ?? fvcFromFV ?? null;
      const back = vtSmooth.length && fvc ? computeBackExtrapolation(vtSmooth, fvc) : { t0: 0, bev: null, valid: false };
      const t0 = back.valid && Number.isFinite(back.t0) ? back.t0 : (vtRaw[0]?.time ?? 0);
      const baselineVolume = vtRaw.length ? interpolateVolumeAtTime(vtRaw, t0) : 0;
      const fev1Abs = vtRaw.length ? interpolateVolumeAtTime(vtRaw, t0 + 1.0) : null;
      const fev1 = fev1Abs != null ? Math.max(0, fev1Abs - baselineVolume) : null;
      const fev1Fvc = fev1 != null && fvc ? fev1 / fvc : null;
      const pef = fvRaw.length ? Math.max(...fvRaw.map(p => p.flow)) : null;
      const fet = vtRaw.length ? Math.max(0, vtRaw[vtRaw.length - 1].time - t0) : null;
      const plateauDelta1s = vtRaw.length ? computePlateauDeltaWithT0(vtRaw, t0, 1.0) : null;
      return { fvc, fev1, fev1Fvc, pef, fet, plateauDelta1s, t0, bev: back.bev, backExtrapolation: back };
    }

    function computeBackExtrapolation(volumeTimeSmooth, fvc) {
      if (!volumeTimeSmooth || volumeTimeSmooth.length < 5 || !fvc) return { t0: null, bev: null, valid: false, reason: 'insufficient data' };
      const startVolume = volumeTimeSmooth[0].volume;
      const startTime = volumeTimeSmooth[0].time;
      const early = volumeTimeSmooth.filter(p => p.time <= startTime + 0.5 || p.volume <= startVolume + 0.25 * fvc);
      const candidates = early.filter(p => Number.isFinite(p.dVolumeDt) && p.dVolumeDt > 0);
      if (!candidates.length) return { t0: null, bev: null, valid: false, reason: 'no positive slope' };
      const best = candidates.reduce((a, b) => b.dVolumeDt > a.dVolumeDt ? b : a);
      const m = best.dVolumeDt;
      if (m <= 0) return { t0: null, bev: null, valid: false, reason: 'invalid slope' };
      const t0 = best.time - (best.volume - startVolume) / m;
      const bev = t0 > startTime ? Math.max(0, interpolateVolumeAtTime(volumeTimeSmooth.map(p => ({ time: p.time, volume: p.volume })), t0) - startVolume) : 0;
      return { t0, bev, maxSlope: m, valid: true, tangentPoint: { time: best.time, volume: best.volume } };
    }

    function interpolateVolumeAtTime(volumeTime, targetTime) {
      if (!volumeTime.length) return null;
      const points = [...volumeTime].sort((a, b) => a.time - b.time);
      if (targetTime <= points[0].time) return points[0].volume;
      for (let i = 1; i < points.length; i++) {
        const prev = points[i - 1]; const curr = points[i];
        if (curr.time >= targetTime) {
          const t = (targetTime - prev.time) / Math.max(curr.time - prev.time, 0.0001);
          return prev.volume + t * (curr.volume - prev.volume);
        }
      }
      return points[points.length - 1].volume;
    }

    function estimateTimeFromVolume(volumeTime, targetVolume) {
      if (!volumeTime.length) return null;
      const points = [...volumeTime].sort((a, b) => a.volume - b.volume);
      if (targetVolume <= points[0].volume) return points[0].time;
      for (let i = 1; i < points.length; i++) {
        const prev = points[i - 1]; const curr = points[i];
        if (curr.volume >= targetVolume) {
          const t = (targetVolume - prev.volume) / Math.max(curr.volume - prev.volume, 0.0001);
          return prev.time + t * (curr.time - prev.time);
        }
      }
      return points[points.length - 1].time;
    }

    function computePlateauDeltaWithT0(volumeTime, t0, windowSec) {
      const last = volumeTime[volumeTime.length - 1];
      const before = interpolateVolumeAtTime(volumeTime, Math.max(t0, last.time - windowSec));
      return last.volume - before;
    }

    function runSpirometryQualityControl(rawSession, config) {
      const preprocessedTrials = rawSession.trials.map(t => preprocessTrial(t, config));
      const trialReports = preprocessedTrials.map(trial => {
        const metrics = computeTrialMetrics(trial, config);
        trial.metrics = metrics;
        const checks = [
          checkMissingCurves(trial),
          checkFetDuration(metrics, rawSession.patient.age, config),
          checkPlateau(trial.volumeTimeRaw, metrics, config),
          checkBackExtrapolatedVolume(metrics, config),
          checkCough(trial.flowVolumeSmooth, trial.volumeTimeRaw, metrics),
          checkCoughLikeNotch(trial.flowVolumeSmooth, trial.volumeTimeRaw, metrics),
          checkCoughBurstRegion(trial.flowVolumeSmooth, trial.volumeTimeRaw, metrics),
          checkAirLeak(trial.flowVolumeSmooth),
          checkSuspectedAirLeak(trial.flowVolumeSmooth),
          checkGlotticClosure(trial.flowVolumeSmooth, trial.volumeTimeRaw, metrics),
          checkMouthpieceObstruction(trial.flowVolumeSmooth, metrics),
          checkInspirationDuringExpiration(trial.flowVolumeSmooth),
          checkSputumVibration(trial.flowVolumeRaw, trial.flowVolumeSmooth),
          checkFlowPlateau(trial.flowVolumeSmooth),
          checkVariableFlow(trial.flowVolumeSmooth),
          checkMetricConsistency(metrics),
          checkLowPefRelativeToFev1(metrics)
        ];
        const quality = classifyAcceptabilityAndUsability(checks, metrics);
        return { trialIndex: trial.index, metrics, checks: flattenChecks(checks), ...quality };
      });
      const bronchospasmWarning = checkBronchospasmAcrossTrials(trialReports);
      if (bronchospasmWarning) trialReports.forEach(t => t.warnings.push(bronchospasmWarning));
      const grades = { fev1: calculateQualityGrade(trialReports, 'fev1', config), fvc: calculateQualityGrade(trialReports, 'fvc', config) };
      const sessionQuality = classifySessionByGrades(grades, bronchospasmWarning, config);
      return { standardMode: config.mode, config, ...sessionQuality, grades, trials: trialReports, safetyWarning: bronchospasmWarning };
    }

    function makeIssue(label, severity, opts = {}) { return { pass: false, label, severity, affectsFev1: false, affectsFvc: false, fev1UsableFalse: false, fvcUsableFalse: false, rejectTrial: false, chart: null, reason: '', ...opts }; }
    function pass() { return { pass: true }; }

    function checkMissingCurves(trial) {
      const missingFV = !trial.flowVolumeRaw || trial.flowVolumeRaw.length === 0;
      const missingVT = !trial.volumeTimeRaw || trial.volumeTimeRaw.length === 0;
      if (missingFV || missingVT) return makeIssue('missing curve', 'critical', { affectsFev1: true, affectsFvc: true, fev1UsableFalse: true, fvcUsableFalse: true, rejectTrial: true, chart: missingFV ? 'flow-volume' : 'volume-time', reason: 'Trial does not have both Flow-Volume and Volume-Time data.' });
      return pass();
    }

    function checkFetDuration(metrics, age, config) {
      if (metrics.fet == null) return pass();
      const minFet = age < 10 ? config.minFetUnder10 : config.minFetAge10Plus;
      if (metrics.fet >= minFet) return pass();
      return makeIssue('short exhalation', 'major', { affectsFvc: true, fvcUsableFalse: true, chart: 'volume-time', xMin: Math.max(0, (metrics.t0 || 0) + metrics.fet - 0.8), xMax: (metrics.t0 || 0) + metrics.fet + 0.2, yMin: Math.max(0, (metrics.fvc || 0) - 0.35), yMax: (metrics.fvc || 0) + 0.2, reason: `FET ${formatNum(metrics.fet)}s < required ${minFet}s.` });
    }

    function checkPlateau(volumeTime, metrics, config) {
      if (!volumeTime || volumeTime.length < 3 || metrics.plateauDelta1s == null) return pass();
      if (metrics.plateauDelta1s <= config.plateauMaxDeltaL) return pass();
      const last = volumeTime[volumeTime.length - 1];
      return makeIssue('no plateau', 'major', { affectsFvc: true, fvcUsableFalse: true, chart: 'volume-time', xMin: Math.max(0, last.time - config.plateauWindowSec), xMax: last.time, yMin: Math.max(0, last.volume - metrics.plateauDelta1s - 0.08), yMax: last.volume + 0.08, reason: `Volume changed ${formatNum(metrics.plateauDelta1s)}L in last ${config.plateauWindowSec}s.` });
    }

    function checkBackExtrapolatedVolume(metrics, config) {
      if (metrics.bev == null || metrics.fvc == null) return { pass: null, label: 'BEV not available', severity: 'info', reason: 'Back-extrapolation could not calculate BEV.' };
      const threshold = Math.max(config.bevPercentLimit * metrics.fvc, config.bevAbsoluteLimit);
      if (metrics.bev <= threshold) return pass();
      return makeIssue('bad start / high BEV', 'major', { affectsFev1: true, affectsFvc: true, fev1UsableFalse: true, fvcUsableFalse: true, chart: 'volume-time', xMin: Math.max(0, metrics.t0 - 0.2), xMax: metrics.t0 + 1.0, yMin: 0, yMax: Math.min(metrics.fvc, metrics.bev + 0.4), reason: `BEV ${formatNum(metrics.bev)}L > threshold ${formatNum(threshold)}L.` });
    }

    function getExpiratoryFlowVolume(flowVolume) {
      if (!flowVolume || !flowVolume.length) return [];
      const getFlow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : p.flow;
      const peakFlow = Math.max(...flowVolume.map(getFlow));
      const peakIndex = flowVolume.findIndex(p => getFlow(p) === peakFlow);
      if (peakIndex < 0) return flowVolume;
      let endIndex = flowVolume.length - 1;
      for (let i = peakIndex + 3; i < flowVolume.length; i++) { if (getFlow(flowVolume[i]) <= 0.05) { endIndex = i; break; } }
      return flowVolume.slice(0, endIndex + 1);
    }

    function checkCough(flowVolume, volumeTime, metrics) {
      const exp = getExpiratoryFlowVolume(flowVolume);
      const errors = [];
      if (exp.length < 8) return errors;
      const flow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : p.flow;
      const pef = Math.max(...exp.map(flow));
      const peakIndex = exp.findIndex(p => flow(p) === pef);
      const fvc = Math.max(...exp.map(p => p.volume));

      for (let i = 3; i < exp.length - 3; i++) {
        // Không bắt cough ở đoạn đầu đang tăng lên PEF. Đoạn này là initial blast bình thường.
        if (i <= peakIndex + 5 || exp[i].volume < 0.18 * fvc) continue;

        const prev = flow(exp[i - 1]); const curr = flow(exp[i]); const next = flow(exp[i + 1]);
        const sharpChange = Math.abs(next - prev);
        const suddenDrop = prev - curr;
        const suddenRise = next - curr;
        const isCoughLike = curr > 1.0 && (sharpChange > 1.8 || suddenDrop > 1.2 || suddenRise > 1.2);
        if (isCoughLike) {
          const rawTime = estimateTimeFromVolume(volumeTime, exp[i].volume);
          const correctedTime = rawTime == null ? null : rawTime - (metrics.t0 || 0);
          const inFirstSecond = correctedTime != null && correctedTime <= 1.0;
          const w = exp.slice(Math.max(0, i - 5), Math.min(exp.length, i + 6));
          const xs = w.map(p => p.volume); const ys = w.map(flow);
          errors.push(makeIssue(inFirstSecond ? 'cough in first second' : 'cough after first second', inFirstSecond ? 'critical' : 'major', { affectsFev1: inFirstSecond, fev1UsableFalse: inFirstSecond, affectsFvc: false, chart: 'flow-volume', xMin: Math.min(...xs) - 0.1, xMax: Math.max(...xs) + 0.1, yMin: Math.min(...ys) - 0.5, yMax: Math.max(...ys) + 0.5, reason: inFirstSecond ? 'Cough detected in first second; FEV1 is not usable.' : 'Cough-like spike detected after first second; FEV1 can remain usable.' }));
        }
      }
      return mergeErrorList(errors);
    }

    function checkCoughLikeNotch(flowVolume, volumeTime, metrics) {
      const exp = getExpiratoryFlowVolume(flowVolume);
      const errors = [];
      if (exp.length < 10) return errors;

      const flow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : p.flow;
      const pef = Math.max(...exp.map(flow));
      const peakIndex = exp.findIndex(p => flow(p) === pef);
      const fvc = Math.max(...exp.map(p => p.volume));

      for (let i = 3; i < exp.length - 3; i++) {
        // Không bắt suspected cough ở đoạn đầu đang tăng lên PEF.
        // Nếu không chặn, vùng initial blast dốc đứng sẽ bị nhận nhầm là cough.
        if (i <= peakIndex + 5 || exp[i].volume < 0.18 * fvc) continue;

        const prev = flow(exp[i - 1]);
        const curr = flow(exp[i]);
        const next = flow(exp[i + 1]);

        const localDrop = prev - curr;
        const localRecovery = next - curr;
        const dropRatio = prev > 0 ? localDrop / prev : 0;

        const isNotch =
          curr > 1.0 &&
          dropRatio > 0.18 &&
          localDrop > 0.30 &&
          localRecovery > 0.25;

        if (isNotch) {
          const rawTime = estimateTimeFromVolume(volumeTime, exp[i].volume);
          const correctedTime = rawTime == null ? null : rawTime - (metrics.t0 || 0);
          const inFirstSecond = correctedTime != null && correctedTime <= 1.0;
          const w = exp.slice(Math.max(0, i - 4), Math.min(exp.length, i + 5));
          const xs = w.map(p => p.volume);
          const ys = w.map(flow);

          errors.push(makeIssue(
            inFirstSecond ? 'suspected cough in first second' : 'suspected cough after first second',
            'warning',
            {
              affectsFev1: false,
              affectsFvc: false,
              fev1UsableFalse: false,
              fvcUsableFalse: false,
              rejectTrial: false,
              chart: 'flow-volume',
              xMin: Math.min(...xs) - 0.1,
              xMax: Math.max(...xs) + 0.1,
              yMin: Math.min(...ys) - 0.5,
              yMax: Math.max(...ys) + 0.5,
              reason: inFirstSecond
                ? 'Small cough-like notch detected in first second, but not strong enough for hard cough failure.'
                : 'Small cough-like notch detected after first second, but not strong enough for hard cough failure.'
            }
          ));
        }
      }

      return mergeErrorList(errors);
    }

    function checkCoughBurstRegion(flowVolume, volumeTime, metrics) {
      const exp = getExpiratoryFlowVolume(flowVolume);
      const errors = [];
      if (exp.length < 18) return errors;

      const rawFlow = p => Number.isFinite(p.flow) ? p.flow : (Number.isFinite(p.flowSmooth) ? p.flowSmooth : 0);
      const smoothFlow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : rawFlow(p);
      const pef = Math.max(...exp.map(smoothFlow));
      const peakIndex = exp.findIndex(p => smoothFlow(p) === pef);
      const fvc = Math.max(...exp.map(p => p.volume));

      // Cough can appear as a short saw-tooth / notch cluster on the descending limb.
      // This uses RAW flow against the smoothed trend, because smoothing can hide small cough notches.
      const candidate = exp.filter((p, idx) =>
        idx > peakIndex + 5 &&
        p.volume > 0.18 * fvc &&
        p.volume < 0.92 * fvc &&
        smoothFlow(p) > 0.9
      );

      if (candidate.length < 8) return errors;

      const windowSize = 10;
      for (let i = 0; i <= candidate.length - windowSize; i += 2) {
        const w = candidate.slice(i, i + windowSize);
        const xs = w.map(p => p.volume);
        const raw = w.map(rawFlow);
        const smooth = w.map(smoothFlow);
        const residual = raw.map((v, idx) => v - smooth[idx]);
        const span = Math.max(...xs) - Math.min(...xs);
        const rawRange = Math.max(...raw) - Math.min(...raw);
        const residualRange = Math.max(...residual) - Math.min(...residual);

        let notchCount = 0;
        for (let j = 1; j < raw.length - 1; j++) {
          const drop = raw[j - 1] - raw[j];
          const recovery = raw[j + 1] - raw[j];
          const reboundDrop = raw[j] - raw[j + 1];
          const reboundRecovery = raw[j + 2] != null ? raw[j + 2] - raw[j + 1] : 0;

          const localValley = drop > 0.16 && recovery > 0.10;
          const nextValley = reboundDrop > 0.16 && reboundRecovery > 0.10;
          if (localValley || nextValley) notchCount++;
        }

        let residualReversals = 0;
        for (let j = 1; j < residual.length - 1; j++) {
          const d1 = residual[j] - residual[j - 1];
          const d2 = residual[j + 1] - residual[j];
          if (Math.sign(d1) !== Math.sign(d2) && Math.abs(d1) > 0.035 && Math.abs(d2) > 0.035) {
            residualReversals++;
          }
        }

        const compactRegion = span >= 0.12 && span <= 0.75;
        const coughBurst = compactRegion && (
          (notchCount >= 1 && residualRange > 0.22 && rawRange > 0.28) ||
          (notchCount >= 2 && residualRange > 0.16) ||
          (residualReversals >= 3 && residualRange > 0.24 && rawRange > 0.30)
        );

        if (coughBurst) {
          const centerVolume = mean(xs);
          const rawTime = estimateTimeFromVolume(volumeTime, centerVolume);
          const correctedTime = rawTime == null ? null : rawTime - (metrics.t0 || 0);
          const inFirstSecond = correctedTime != null && correctedTime <= 1.0;

          errors.push(makeIssue(
            inFirstSecond ? 'cough in first second' : 'cough after first second',
            inFirstSecond ? 'critical' : 'major',
            {
              affectsFev1: inFirstSecond,
              affectsFvc: false,
              fev1UsableFalse: inFirstSecond,
              fvcUsableFalse: false,
              rejectTrial: false,
              chart: 'flow-volume',
              xMin: Math.min(...xs) - 0.08,
              xMax: Math.max(...xs) + 0.08,
              yMin: Math.min(...raw) - 0.4,
              yMax: Math.max(...raw) + 0.4,
              reason: inFirstSecond
                ? 'Short saw-tooth cough burst detected in the first second; FEV1 is not usable.'
                : 'Short saw-tooth cough burst detected after the first second; FEV1 can remain usable.'
            }
          ));
        }
      }

      return mergeErrorList(errors);
    }

    function findLoopJoinGapBox(flowVolume, options = {}) {
      if (!flowVolume || flowVolume.length < 8) return null;

      const startCount = Math.min(options.startCount || 12, flowVolume.length);
      const endCount = Math.min(options.endCount || 20, flowVolume.length);
      const startWindow = flowVolume.slice(0, startCount);
      const endWindow = flowVolume.slice(Math.max(0, flowVolume.length - endCount));

      // Điểm nối đầu: điểm gần zero-flow nhất ở đoạn đầu loop.
      const startPoint = startWindow.reduce((best, p) =>
        Math.abs(p.flow) < Math.abs(best.flow) ? p : best,
        startWindow[0]
      );

      // Điểm nối cuối: điểm gần zero-flow nhất ở đoạn cuối loop.
      const endPoint = endWindow.reduce((best, p) =>
        Math.abs(p.flow) < Math.abs(best.flow) ? p : best,
        endWindow[0]
      );

      const gapVolume = Math.abs(endPoint.volume - startPoint.volume);
      const gapFlow = Math.abs(endPoint.flow - startPoint.flow);
      const bothNearZeroFlow = Math.abs(startPoint.flow) <= (options.zeroFlowLimit || 1.0) &&
        Math.abs(endPoint.flow) <= (options.zeroFlowLimit || 1.0);

      if (!bothNearZeroFlow) return null;

      const xPad = options.xPad ?? 0.08;
      const yPad = options.yPad ?? 0.28;
      const minWidth = options.minWidth ?? 0.22;
      const minHeight = options.minHeight ?? 0.70;
      const maxWidth = options.maxWidth ?? 0.75;
      const maxHeight = options.maxHeight ?? 3.00;

      let xMin = Math.min(startPoint.volume, endPoint.volume) - xPad;
      let xMax = Math.max(startPoint.volume, endPoint.volume) + xPad;
      let yMin = Math.min(startPoint.flow, endPoint.flow) - yPad;
      let yMax = Math.max(startPoint.flow, endPoint.flow) + yPad;

      // Giữ box nhỏ nhưng vẫn nhìn rõ như mẫu bác sĩ khoanh.
      if (xMax - xMin < minWidth) {
        const midX = (xMin + xMax) / 2;
        xMin = midX - minWidth / 2;
        xMax = midX + minWidth / 2;
      }
      if (yMax - yMin < minHeight) {
        const midY = (yMin + yMax) / 2;
        yMin = midY - minHeight / 2;
        yMax = midY + minHeight / 2;
      }
      if (xMax - xMin > maxWidth) {
        const midX = (startPoint.volume + endPoint.volume) / 2;
        xMin = midX - maxWidth / 2;
        xMax = midX + maxWidth / 2;
      }
      if (yMax - yMin > maxHeight) {
        const midY = (startPoint.flow + endPoint.flow) / 2;
        yMin = midY - maxHeight / 2;
        yMax = midY + maxHeight / 2;
      }

      return {
        startPoint,
        endPoint,
        gapVolume,
        gapFlow,
        xMin: Math.max(0, xMin),
        xMax,
        yMin,
        yMax
      };
    }

    function checkAirLeak(flowVolume) {
      // Air leak trên Flow-Volume được hiểu là điểm mở và điểm đóng của loop không khớp nhau.
      // Vì vậy chỉ vẽ một box nhỏ ở vùng nối đầu/cuối, không khoanh cả đoạn đầu curve.
      const gap = findLoopJoinGapBox(flowVolume, {
        startCount: 12,
        endCount: 24,
        zeroFlowLimit: 1.0,
        xPad: 0.08,
        yPad: 0.28,
        minWidth: 0.22,
        minHeight: 0.70,
        maxWidth: 0.75,
        maxHeight: 3.00
      });

      if (!gap) return pass();

      const isHardLeak = gap.gapVolume >= 0.12 || gap.gapFlow >= 0.45;
      if (!isHardLeak) return pass();

      return makeIssue('air leak', 'major', {
        affectsFev1: true,
        affectsFvc: true,
        fev1UsableFalse: true,
        fvcUsableFalse: true,
        rejectTrial: true,
        chart: 'flow-volume',
        xMin: gap.xMin,
        xMax: gap.xMax,
        yMin: gap.yMin,
        yMax: gap.yMax,
        reason: `Loop start/end points do not match: volume gap=${formatNum(gap.gapVolume)}L, flow gap=${formatNum(gap.gapFlow)}L/s.`
      });
    }

    function checkSuspectedAirLeak(flowVolume) {
      // Suspected air leak cũng chỉ vẽ ở điểm nối loop, nhưng ngưỡng nhẹ hơn và không reject trial.
      const gap = findLoopJoinGapBox(flowVolume, {
        startCount: 12,
        endCount: 24,
        zeroFlowLimit: 1.0,
        xPad: 0.07,
        yPad: 0.25,
        minWidth: 0.20,
        minHeight: 0.65,
        maxWidth: 0.65,
        maxHeight: 2.50
      });

      if (!gap) return pass();

      const suspicious = gap.gapVolume >= 0.06 || gap.gapFlow >= 0.25;
      const alreadyHardLeak = gap.gapVolume >= 0.12 || gap.gapFlow >= 0.45;
      if (!suspicious || alreadyHardLeak) return pass();

      return makeIssue('suspected air leak', 'warning', {
        affectsFev1: false,
        affectsFvc: false,
        fev1UsableFalse: false,
        fvcUsableFalse: false,
        rejectTrial: false,
        chart: 'flow-volume',
        xMin: gap.xMin,
        xMax: gap.xMax,
        yMin: gap.yMin,
        yMax: gap.yMax,
        reason: `Small mismatch between loop start/end points: volume gap=${formatNum(gap.gapVolume)}L, flow gap=${formatNum(gap.gapFlow)}L/s.`
      });
    }

    function checkGlotticClosure(flowVolume, volumeTime, metrics) {
      const exp = getExpiratoryFlowVolume(flowVolume);
      if (exp.length < 8) return pass();
      const flow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : p.flow;
      for (let i = 3; i < exp.length - 3; i++) {
        const prevFlow = flow(exp[i - 1]); const currFlow = flow(exp[i]);
        const afterFlows = exp.slice(i, Math.min(i + 5, exp.length)).map(p => Math.abs(flow(p)));
        const suddenDropToZero = prevFlow > 1.5 && Math.abs(currFlow) < 0.2 && afterFlows.every(f => f < 0.35);
        if (suddenDropToZero) {
          const rawTime = estimateTimeFromVolume(volumeTime, exp[i].volume);
          const correctedTime = rawTime == null ? null : rawTime - (metrics.t0 || 0);
          const inFirstSecond = correctedTime != null && correctedTime <= 1.0;
          return makeIssue('glottic closure', 'critical', { affectsFev1: inFirstSecond, affectsFvc: true, fev1UsableFalse: inFirstSecond, fvcUsableFalse: true, rejectTrial: inFirstSecond, chart: 'flow-volume', xMin: Math.max(0, exp[i].volume - 0.2), xMax: exp[i].volume + 0.4, yMin: -0.5, yMax: prevFlow + 0.5, reason: 'Flow suddenly drops close to zero, suggesting glottic closure.' });
        }
      }
      return pass();
    }

    function checkMouthpieceObstruction(flowVolume, metrics) {
      const exp = getExpiratoryFlowVolume(flowVolume);
      if (exp.length < 10 || metrics.pef == null) return pass();
      const flow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : p.flow;
      const flows = exp.filter(p => flow(p) > 0.5).map(flow);
      if (flows.length < 8) return pass();
      const pefLow = metrics.pef < 1.5;
      const flattened = Math.max(...flows) - Math.min(...flows) < 1.0;
      if (pefLow && flattened) return makeIssue('suspected mouthpiece obstruction', 'major', { affectsFev1: true, affectsFvc: true, fev1UsableFalse: true, fvcUsableFalse: true, rejectTrial: true, chart: 'flow-volume', xMin: 0, xMax: metrics.fvc || 2, yMin: -0.5, yMax: Math.max(1.5, metrics.pef + 0.4), reason: 'Low PEF and flattened flow-volume curve suggest obstruction by tongue/mouthpiece.' });
      return pass();
    }

    function checkInspirationDuringExpiration(flowVolume) {
      const exp = getExpiratoryFlowVolume(flowVolume);
      if (exp.length < 10) return pass();
      const flow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : p.flow;
      const negative = exp.filter(p => p.volume > 0.2 && flow(p) < -0.5);
      if (negative.length >= 3) {
        const xs = negative.map(p => p.volume); const ys = negative.map(flow);
        return makeIssue('inspiration during expiration', 'major', { affectsFvc: true, fvcUsableFalse: true, chart: 'flow-volume', xMin: Math.min(...xs) - 0.1, xMax: Math.max(...xs) + 0.1, yMin: Math.min(...ys) - 0.4, yMax: 0.4, reason: 'Negative flow appears during expiratory maneuver.' });
      }
      return pass();
    }

    function checkSputumVibration(flowRaw, flowSmooth) {
      const expRaw = getExpiratoryFlowVolume(flowRaw);
      const expSmooth = getExpiratoryFlowVolume(flowSmooth);
      const n = Math.min(expRaw.length, expSmooth.length);
      if (n < 25) return pass();
      const residuals = [];
      for (let i = 0; i < n; i++) residuals.push(expRaw[i].flow - (Number.isFinite(expSmooth[i].flowSmooth) ? expSmooth[i].flowSmooth : expSmooth[i].flow));
      let directionChanges = 0;
      for (let i = 2; i < residuals.length - 2; i++) if (Math.sign(residuals[i] - residuals[i - 1]) !== Math.sign(residuals[i + 1] - residuals[i]) && Math.abs(residuals[i]) > 0.03) directionChanges++;
      const directionChangesRatio = directionChanges / n;
      const residualStd = std(residuals);
      if (directionChangesRatio > 0.28 && residualStd > 0.08) {
        const xs = expRaw.map(p => p.volume); const ys = expRaw.map(p => p.flow);
        return makeIssue('sputum vibration', 'warning', { chart: 'flow-volume', xMin: Math.min(...xs), xMax: Math.max(...xs), yMin: Math.min(...ys) - 0.3, yMax: Math.max(...ys) + 0.3, reason: 'High-frequency residual oscillation detected.' });
      }
      return pass();
    }

    function checkFlowPlateau(flowVolume) {
      const exp = getExpiratoryFlowVolume(flowVolume);
      if (exp.length < 20) return pass();

      const flow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : p.flow;
      const pef = Math.max(...exp.map(flow));
      const nearPeak = exp.filter(p => flow(p) >= 0.70 * pef);
      if (nearPeak.length < 8) return pass();

      const windowSize = 8;
      for (let i = 0; i <= nearPeak.length - windowSize; i++) {
        const w = nearPeak.slice(i, i + windowSize);
        const flows = w.map(flow);
        const xs = w.map(p => p.volume);
        const volumeSpan = Math.max(...xs) - Math.min(...xs);
        const flowRange = Math.max(...flows) - Math.min(...flows);
        const slope = Math.abs(linearRegression(xs, flows).slope);

        if (volumeSpan >= 0.25 && flowRange <= 0.45 && slope <= 0.8) {
          return makeIssue('flow plateau', 'warning', {
            chart: 'flow-volume',
            xMin: Math.min(...xs) - 0.05,
            xMax: Math.max(...xs) + 0.05,
            yMin: Math.min(...flows) - 0.3,
            yMax: Math.max(...flows) + 0.3,
            reason: 'Near-PEF flow remains almost flat across a volume segment; labeled as flow plateau, not Volume-Time end plateau.'
          });
        }
      }

      return pass();
    }

    function linearRegression(xs, ys) {
      const xMean = mean(xs);
      const yMean = mean(ys);
      let num = 0;
      let den = 0;
      for (let i = 0; i < xs.length; i++) {
        num += (xs[i] - xMean) * (ys[i] - yMean);
        den += Math.pow(xs[i] - xMean, 2);
      }
      const slope = den === 0 ? 0 : num / den;
      const intercept = yMean - slope * xMean;
      return { slope, intercept };
    }

    function residualStatsAgainstTrend(points, flowGetter) {
      const xs = points.map(p => p.volume);
      const ys = points.map(flowGetter);
      const { slope, intercept } = linearRegression(xs, ys);
      const residuals = ys.map((y, i) => y - (slope * xs[i] + intercept));
      return {
        residualStd: std(residuals),
        residualRange: Math.max(...residuals) - Math.min(...residuals),
        slope,
        xs,
        ys,
        residuals
      };
    }

    function checkVariableFlow(flowVolume) {
      const exp = getExpiratoryFlowVolume(flowVolume);
      if (exp.length < 30) return pass();

      const flow = p => Number.isFinite(p.flowSmooth) ? p.flowSmooth : p.flow;
      const pef = Math.max(...exp.map(flow));
      const peakIndex = exp.findIndex(p => flow(p) === pef);
      const fvc = Math.max(...exp.map(p => p.volume));

      // Only evaluate descending limb after PEF. Do not evaluate natural rise-to-PEF segment.
      const descending = exp.filter((p, idx) =>
        idx > peakIndex + 8 &&
        p.volume > 0.25 * fvc &&
        p.volume < 0.92 * fvc &&
        flow(p) > 0.8
      );

      if (descending.length < 25) return pass();

      const windowSize = 16;
      for (let i = 0; i <= descending.length - windowSize; i += 5) {
        const w = descending.slice(i, i + windowSize);
        const stats = residualStatsAgainstTrend(w, flow);
        const meanFlow = mean(stats.ys);

        // Detect oscillation after removing natural descending trend.
        if (stats.residualStd > 0.38 && stats.residualRange > 1.0 && meanFlow > 1.2) {
          return makeIssue('variable flow', 'warning', {
            chart: 'flow-volume',
            xMin: Math.min(...stats.xs) - 0.1,
            xMax: Math.max(...stats.xs) + 0.1,
            yMin: Math.min(...stats.ys) - 0.4,
            yMax: Math.max(...stats.ys) + 0.4,
            reason: 'Descending limb has strong residual oscillation after subtracting the local trend.'
          });
        }
      }

      return pass();
    }

    function checkMetricConsistency(metrics) {
      if (metrics.fev1 != null && metrics.fvc != null && metrics.fev1 > metrics.fvc + 0.001) return makeIssue('invalid metric relation: FEV1 > FVC', 'critical', { affectsFev1: true, affectsFvc: true, fev1UsableFalse: true, fvcUsableFalse: true, rejectTrial: true, reason: 'FEV1 cannot be greater than FVC; check parsing, sensor, or trial pairing.' });
      return pass();
    }

    function checkLowPefRelativeToFev1(metrics) {
      if (metrics.pef != null && metrics.fev1 != null && metrics.fev1 > 0 && metrics.pef / metrics.fev1 < 1.5) return makeIssue('low PEF relative to FEV1', 'warning', { reason: 'PEF/FEV1 < 1.5; possible poor initial blast. Warning only, not a hard failure.' });
      return pass();
    }

    function checkBronchospasmAcrossTrials(trialReports) {
      const fev1Values = trialReports.map(t => t.metrics.fev1).filter(v => v != null);
      if (fev1Values.length < 2) return null;
      const first = fev1Values[0];
      const minLater = Math.min(...fev1Values.slice(1));
      if (first > 0 && (first - minLater) / first > 0.20) return makeIssue('possible bronchospasm', 'critical', { chart: 'session', reason: 'FEV1 decreased by more than 20% compared with first trial. Consider stopping for safety.' });
      return null;
    }

    function flattenChecks(checks) { const out = []; checks.forEach(c => Array.isArray(c) ? out.push(...c) : c && out.push(c)); return out; }

    function classifyAcceptabilityAndUsability(checks, metrics) {
      let fev1Acceptable = true, fvcAcceptable = true, fev1Usable = true, fvcUsable = true, rejected = false;
      const errors = [], warnings = [];
      flattenChecks(checks).forEach(r => {
        if (!r || r.pass === true || r.pass === null) return;
        if (r.severity === 'warning') warnings.push(r); else errors.push(r);
        if (r.affectsFev1) fev1Acceptable = false;
        if (r.affectsFvc) fvcAcceptable = false;
        if (r.fev1UsableFalse) fev1Usable = false;
        if (r.fvcUsableFalse) fvcUsable = false;
        if (r.rejectTrial) rejected = true;
      });
      if (rejected) { fev1Acceptable = false; fvcAcceptable = false; fev1Usable = false; fvcUsable = false; }
      const trialAcceptable = fev1Acceptable && fvcAcceptable && !rejected && errors.length === 0;
      const trialUsable = !rejected && (fev1Usable || fvcUsable);
      return { fev1: { value: metrics.fev1, acceptable: fev1Acceptable, usable: fev1Usable, errors: errors.filter(e => e.affectsFev1 || e.fev1UsableFalse).map(e => e.label) }, fvc: { value: metrics.fvc, acceptable: fvcAcceptable, usable: fvcUsable, errors: errors.filter(e => e.affectsFvc || e.fvcUsableFalse).map(e => e.label) }, trial: { acceptable: trialAcceptable, usable: trialUsable, rejected }, fev1Acceptable, fvcAcceptable, fev1Usable, fvcUsable, trialAcceptable, usable: trialUsable, rejected, errors, warnings };
    }

    function calculateQualityGrade(trialReports, measure, config) {
      const acceptable = trialReports.filter(t => t[measure]?.acceptable && Number.isFinite(t[measure].value)).map(t => t[measure].value).sort((a, b) => b - a);
      const usable = trialReports.filter(t => t[measure]?.usable && Number.isFinite(t[measure].value)).map(t => t[measure].value).sort((a, b) => b - a);
      const diff = acceptable.length >= 2 ? Math.abs(acceptable[0] - acceptable[1]) : null;
      let grade = 'F';
      if (acceptable.length >= 3 && diff <= 0.150) grade = 'A';
      else if (acceptable.length === 2 && diff <= 0.150) grade = 'B';
      else if (acceptable.length >= 2 && diff <= 0.200) grade = 'C';
      else if (acceptable.length >= 2 && diff <= 0.250) grade = 'D';
      else if (acceptable.length >= 1) grade = 'E';
      else if (usable.length >= 1) grade = 'U';
      else grade = 'F';
      return { grade, acceptableCount: acceptable.length, usableCount: usable.length, bestDiff: diff, values: acceptable };
    }

    function classifySessionByGrades(grades, safetyWarning, config) {
      const passGrades = config.passLevel === 'ABC' ? ['A', 'B', 'C'] : ['A', 'B'];
      const fev1Pass = passGrades.includes(grades.fev1.grade);
      const fvcPass = passGrades.includes(grades.fvc.grade);
      const hasSafety = !!safetyWarning;
      let sessionStatus = 'NEED_REPEAT';
      if (fev1Pass && fvcPass && !hasSafety) sessionStatus = 'PASS';
      else if (['A','B','C','D','E','U'].includes(grades.fev1.grade) && ['A','B','C','D','E','U'].includes(grades.fvc.grade) && !hasSafety) sessionStatus = 'USABLE_WITH_CAUTION';
      return { sessionStatus, recommendation: sessionStatus === 'PASS' ? 'Hô hấp đồ đạt chuẩn. Có thể chuyển sang GLI interpretation.' : sessionStatus === 'USABLE_WITH_CAUTION' ? 'Một số chỉ số có thể dùng thận trọng. Cần xem rõ FEV1/FVC usable trước khi diễn giải.' : 'Hô hấp đồ chưa đạt chuẩn. Cần đo lại hoặc kiểm tra lỗi kỹ thuật trước khi diễn giải GLI.' };
    }

    function mean(arr) { return arr.reduce((a, b) => a + b, 0) / Math.max(arr.length, 1); }
    function std(arr) { const m = mean(arr); return Math.sqrt(mean(arr.map(v => Math.pow(v - m, 2)))); }

    function mergeErrorList(errors) {
      const merged = [];
      errors.forEach(error => {
        const found = merged.find(item => item.label === error.label && item.chart === error.chart && error.xMin <= item.xMax + 0.25 && error.xMax >= item.xMin - 0.25);
        if (found) { found.xMin = Math.min(found.xMin, error.xMin); found.xMax = Math.max(found.xMax, error.xMax); found.yMin = Math.min(found.yMin, error.yMin); found.yMax = Math.max(found.yMax, error.yMax); } else merged.push({ ...error });
      });
      return merged;
    }
    function formatNum(value) { if (value == null || Number.isNaN(value)) return 'NA'; return Number(value).toFixed(3); }
    function getSelectedTrialIndex() { const value = document.getElementById('trial-filter').value; return value === 'all' ? 'all' : Number(value); }
    function updateTrialFilterOptions() {
      const select = document.getElementById('trial-filter'); const oldValue = select.value || 'all'; select.innerHTML = '<option value="all">All trials</option>';
      const trialCount = session ? session.trials.length : 0;
      for (let i = 0; i < trialCount; i++) { const option = document.createElement('option'); option.value = String(i); option.textContent = `Trial ${i + 1}`; select.appendChild(option); }
      select.value = Array.from(select.options).some(o => o.value === oldValue) ? oldValue : 'all';
    }
    function getOffsetStep() { return getConfig().offsetStep; }
    function getDisplayX(x, trialIndex) { return x + trialIndex * getOffsetStep(); }
    function getVisibleTrials() { if (!session) return []; const selected = getSelectedTrialIndex(); if (selected === 'all') return session.trials; return session.trials.filter(t => t.index === selected); }
    function renderAll() { if (!session) return; renderFlowVolumeChart(); renderVolumeTimeChart(); }
    function renderFlowVolumeChart() {
      const trials = getVisibleTrials();
      const allPoints = session.trials.flatMap(t => t.flowVolumeRaw.map(p => ({ x: getDisplayX(p.volume, t.index), y: p.flow })));
      const maxX = Math.max(8, ...allPoints.map(p => p.x), 8);
      renderChart({ containerId: 'flow-volume-chart', trials, pointMapper: t => t.flowVolumeRaw.map(p => ({ x: getDisplayX(p.volume, t.index), y: p.flow })), xDomain: [0, maxX + 0.8], yDomain: [-8, 8], xLabel: 'Volume (L) + offset', yLabel: 'Flow (L/s)', chartType: 'flow-volume' });
    }
    function renderVolumeTimeChart() {
      const trials = getVisibleTrials();
      const allPoints = session.trials.flatMap(t => t.volumeTimeRaw.map(p => ({ x: getDisplayX(p.time, t.index), y: p.volume })));
      const maxX = Math.max(10, ...allPoints.map(p => p.x), 10); const maxY = Math.max(4, ...allPoints.map(p => p.y), 4);
      renderChart({ containerId: 'volume-time-chart', trials, pointMapper: t => t.volumeTimeRaw.map(p => ({ x: getDisplayX(p.time, t.index), y: p.volume })), xDomain: [0, maxX + 0.8], yDomain: [0, maxY + 0.5], xLabel: 'Time (s) + offset', yLabel: 'Volume (L)', chartType: 'volume-time' });
    }
    function renderChart(options) {
      const { width, height, margin } = chartConfig; const innerWidth = width - margin.left - margin.right; const innerHeight = height - margin.top - margin.bottom;
      d3.select(`#${options.containerId}`).selectAll('*').remove();
      const xScale = d3.scaleLinear().domain(options.xDomain).range([0, innerWidth]); const yScale = d3.scaleLinear().domain(options.yDomain).range([innerHeight, 0]);
      const svgRoot = d3.select(`#${options.containerId}`).append('svg').attr('width', width).attr('height', height);
      const svg = svgRoot.append('g').attr('transform', `translate(${margin.left}, ${margin.top})`);
      svg.append('rect').attr('width', innerWidth).attr('height', innerHeight).attr('fill', '#fff');
      svg.append('g').attr('class', 'grid').attr('transform', `translate(0, ${innerHeight})`).call(d3.axisBottom(xScale).ticks(10).tickSize(-innerHeight));
      svg.append('g').attr('class', 'grid').call(d3.axisLeft(yScale).ticks(8).tickSize(-innerWidth));
      const line = d3.line().x(d => xScale(d.x)).y(d => yScale(d.y));
      options.trials.forEach(trial => { const pts = options.pointMapper(trial); svg.append('path').datum(pts).attr('fill', 'none').attr('stroke', COLORS[trial.index % COLORS.length]).attr('stroke-width', 2).attr('d', line); });
      svg.append('text').attr('x', innerWidth / 2).attr('y', innerHeight + 40).attr('text-anchor', 'middle').text(options.xLabel);
      svg.append('text').attr('transform', 'rotate(-90)').attr('x', -innerHeight / 2).attr('y', -42).attr('text-anchor', 'middle').text(options.yLabel);
      drawLegend(svg, options.trials, innerWidth); drawErrorLabels(svg, xScale, yScale, options.chartType);
    }
    function drawLegend(svg, trials, innerWidth) {
      const legend = svg.append('g').attr('transform', `translate(${Math.max(0, innerWidth - 120)}, 8)`);
      trials.forEach((trial, row) => { const item = legend.append('g').attr('transform', `translate(0, ${row * 18})`); item.append('line').attr('x1', 0).attr('x2', 22).attr('y1', 5).attr('y2', 5).attr('stroke', COLORS[trial.index % COLORS.length]).attr('stroke-width', 3); item.append('text').attr('class', 'legend-text').attr('x', 28).attr('y', 9).text(`Trial ${trial.index + 1}`); });
    }
    function drawErrorLabels(svg, xScale, yScale, chartType) {
      if (!qcReport) return;
      const selected = getSelectedTrialIndex();
      const errors = qcReport.trials
        .flatMap(t => [...t.errors, ...t.warnings]
          .filter(e => e.chart === chartType)
          .map(e => ({ ...e, trialIndex: t.trialIndex })))
        .filter(e => selected === 'all' || e.trialIndex === selected);

      const sideItems = [];

      errors.forEach(error => {
        if ([error.xMin, error.xMax, error.yMin, error.yMax].some(v => v == null || Number.isNaN(v))) return;

        const color = LABEL_COLORS[error.label] || '#333';
        const errorKey = buildErrorKey(error);
        const displayXMin = getDisplayX(error.xMin, error.trialIndex);
        const displayXMax = getDisplayX(error.xMax, error.trialIndex);
        const x1 = xScale(displayXMin);
        const x2 = xScale(displayXMax);
        const y1 = yScale(error.yMax);
        const y2 = yScale(error.yMin);

        // Chỉ vẽ box trên vùng lỗi, không viết chữ trực tiếp lên box.
        svg.append('rect')
          .attr('class', 'label-box error-overlay-rect')
          .attr('data-error-key', errorKey)
          .attr('x', Math.min(x1, x2))
          .attr('y', Math.min(y1, y2))
          .attr('width', Math.abs(x2 - x1))
          .attr('height', Math.abs(y2 - y1))
          .attr('stroke', color)
          .attr('fill', color);

        sideItems.push({
          key: errorKey,
          label: error.label,
          trialIndex: error.trialIndex,
          severity: error.severity,
          color
        });
      });

      drawErrorListOnRight(svg, sideItems);
    }

    function buildErrorKey(error) {
      return `${error.label}-T${error.trialIndex + 1}-${error.severity}`;
    }

    function highlightErrorBoxes(svg, activeKey) {
      const rects = svg.selectAll('.error-overlay-rect');
      rects
        .classed('error-overlay-dimmed', true)
        .classed('error-overlay-active', false);

      rects
        .filter(function () { return this.getAttribute('data-error-key') === activeKey; })
        .classed('error-overlay-dimmed', false)
        .classed('error-overlay-active', true);
    }

    function clearErrorBoxHighlight(svg) {
      svg.selectAll('.error-overlay-rect')
        .classed('error-overlay-dimmed', false)
        .classed('error-overlay-active', false);
    }

    function drawErrorListOnRight(svg, items) {
      const { width, margin } = chartConfig;
      const innerWidth = width - margin.left - margin.right;
      const x = innerWidth + 18;
      const startY = 78;
      const rowHeight = 18;

      const unique = [];
      const seen = new Set();

      items.forEach(item => {
        const key = item.key;
        if (!seen.has(key)) {
          seen.add(key);
          unique.push(item);
        }
      });

      const group = svg.append('g')
        .attr('class', 'error-list')
        .attr('transform', `translate(${x}, ${startY})`);

      group.append('text')
        .attr('x', 0)
        .attr('y', -12)
        .attr('font-size', 12)
        .attr('font-weight', 'bold')
        .attr('fill', '#333')
        .text('Detected errors');

      if (!unique.length) {
        group.append('text')
          .attr('x', 0)
          .attr('y', 8)
          .attr('font-size', 12)
          .attr('fill', '#777')
          .text('None');
        return;
      }

      unique.slice(0, 15).forEach((item, i) => {
        const row = group.append('g')
          .attr('class', 'error-list-item')
          .attr('data-error-key', item.key)
          .on('mouseenter', () => highlightErrorBoxes(svg, item.key))
          .on('mouseleave', () => clearErrorBoxHighlight(svg))
          .attr('transform', `translate(0, ${i * rowHeight})`);

        row.append('rect')
          .attr('x', 0)
          .attr('y', -8)
          .attr('width', 10)
          .attr('height', 10)
          .attr('rx', 2)
          .attr('fill', item.color)
          .attr('fill-opacity', 0.8);

        row.append('text')
          .attr('x', 15)
          .attr('y', 1)
          .attr('font-size', 12)
          .attr('font-weight', 'bold')
          .attr('fill', item.color)
          .text(`${item.label} T${item.trialIndex + 1}`);
      });

      if (unique.length > 15) {
        group.append('text')
          .attr('x', 15)
          .attr('y', unique.slice(0, 15).length * rowHeight + 1)
          .attr('font-size', 12)
          .attr('fill', '#777')
          .text(`+${unique.length - 15} more`);
      }
    }

    function renderSummary() {
      if (!qcReport) return;
      const selected = getSelectedTrialIndex(); const visibleTrials = selected === 'all' ? qcReport.trials : qcReport.trials.filter(t => t.trialIndex === selected);
      const errorCounts = {}; visibleTrials.forEach(t => [...t.errors, ...t.warnings].forEach(e => { errorCounts[e.label] = (errorCounts[e.label] || 0) + 1; }));
      const errorText = Object.keys(errorCounts).length ? Object.entries(errorCounts).map(([k, v]) => `- ${k}: ${v}`).join('\n') : '- Không phát hiện lỗi trong view hiện tại';
      const selectedText = selected === 'all' ? 'All trials' : `Trial ${selected + 1}`;
      document.getElementById('summary').textContent =
        `Session status: ${qcReport.sessionStatus}\n` +
        `Standard mode: ${qcReport.standardMode}\n` +
        `Current view: ${selectedText}\n` +
        `FEV1 grade: ${qcReport.grades.fev1.grade} | acceptable=${qcReport.grades.fev1.acceptableCount} | usable=${qcReport.grades.fev1.usableCount} | diff=${formatNum(qcReport.grades.fev1.bestDiff)} L\n` +
        `FVC grade: ${qcReport.grades.fvc.grade} | acceptable=${qcReport.grades.fvc.acceptableCount} | usable=${qcReport.grades.fvc.usableCount} | diff=${formatNum(qcReport.grades.fvc.bestDiff)} L\n` +
        `Recommendation: ${qcReport.recommendation}\n\n` +
        `Errors / warnings in current view:\n${errorText}`;
    }
    function renderTrialTable() {
      if (!qcReport) { document.getElementById('trial-table').innerHTML = ''; return; }
      const rows = qcReport.trials.map(t => {
        const status = t.trial.acceptable ? '<span class="status-pass">PASS</span>' : t.trial.usable ? '<span class="status-warn">USABLE</span>' : '<span class="status-fail">FAIL</span>';
        const errorList = t.errors.length ? t.errors.map(e => `<div><b>${escapeHtml(e.label)}</b>: ${escapeHtml(e.reason)}</div>`).join('') : '<span class="status-pass">No major error</span>';
        const warningList = t.warnings.length ? t.warnings.map(e => `<div><b>${escapeHtml(e.label)}</b>: ${escapeHtml(e.reason)}</div>`).join('') : '';
        return `<tr><td>Trial ${t.trialIndex + 1}</td><td>${status}</td><td>${t.trial.rejected ? 'YES' : 'NO'}</td><td>${t.fev1.acceptable ? 'A' : '-'} / ${t.fev1.usable ? 'U' : '-'}</td><td>${t.fvc.acceptable ? 'A' : '-'} / ${t.fvc.usable ? 'U' : '-'}</td><td>FEV1=${formatNum(t.metrics.fev1)} L<br>FVC=${formatNum(t.metrics.fvc)} L<br>FEV1/FVC=${formatNum(t.metrics.fev1Fvc)}<br>PEF=${formatNum(t.metrics.pef)} L/s<br>FET=${formatNum(t.metrics.fet)} s<br>plateau Δ=${formatNum(t.metrics.plateauDelta1s)} L<br>T0=${formatNum(t.metrics.t0)} s<br>BEV=${formatNum(t.metrics.bev)} L</td><td>${errorList}${warningList}</td></tr>`;
      }).join('');
      document.getElementById('trial-table').innerHTML = `<table><thead><tr><th>Trial</th><th>Trial QC</th><th>Rejected</th><th>FEV1 A/U</th><th>FVC A/U</th><th>Metrics</th><th>Errors / warnings</th></tr></thead><tbody>${rows}</tbody></table>`;
    }
    function escapeHtml(str) { return String(str).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#039;'); }
    function exportQCJson() {
      if (!qcReport) { alert('Chưa có QC report để export.'); return; }
      const payload = { exportedAt: new Date().toISOString(), report: qcReport };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = `spirometry-qc-v2-report-${Date.now()}.json`; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    }
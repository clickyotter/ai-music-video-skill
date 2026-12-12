const $ = (sel) => document.querySelector(sel)
const canvas = $('canvas'),
  g = canvas.getContext('2d'),
  seek = $('input')
const cuts = [...$('#cuts').children],
  titles = ['频率', '共振', '跃迁', '回声']
const pi = 2 * Math.PI,
  reduce = matchMedia('(prefers-reduced-motion: reduce)')
let audio,
  buffer,
  source,
  start = 0,
  t = 0,
  raf = 0,
  previous = -1,
  running = false,
  last = 0
const bars = Array.from({ length: 128 }, (_, i) => {
  const bar = document.createElement('span')
  bar.style.height = (i % 4 === 0 ? 99 : 18 + Math.abs(Math.sin(i * 0.42) * Math.cos(i * 1.63)) * 64) + '%'
  $('#wave').prepend(bar)
  return bar
}).reverse()
// Four eight-beat phrases. Precompute a mono buffer once so seeking never piles up voices.
function compose(ctx) {
  const rate = 24000,
    out = ctx.createBuffer(1, rate * 16, rate),
    data = out.getChannelData(0)
  let seed = 803
  const note = (m) => 440 * 2 ** ((m - 69) / 12)
  function add(when, length, wave) {
    const offset = Math.round(when * rate)
    for (let i = 0; i < length * rate && offset + i < data.length; i++) {
      const s = i / rate
      data[offset + i] += wave(s) * Math.min(1, i / 80, (length - s) * 36)
    }
  }
  const chords = [
    [45, 52, 57, 60, 64, 71],
    [41, 48, 57, 60, 64, 69],
    [48, 55, 59, 62, 64, 67],
    [43, 50, 55, 59, 62, 69],
  ]
  for (let j = 0; j < 32; j++) {
    const chord = chords[Math.floor(j / 8)],
      beat = j * 0.5
    add(beat, 0.36, (s) => 0.47 * Math.exp(-11 * s) * Math.sin(pi * (49 * s + 2.4 * (1 - Math.exp(-47 * s)))))
    const bass = note(chord[j % 4 === 3 ? 1 : 0] - 12)
    add(
      beat,
      0.46,
      (s) => 0.21 * Math.exp(-4 * s) * (Math.sin(pi * bass * s) + 0.24 * Math.sin(2 * pi * bass * s)),
    )
    for (const d of [0.25, 0.0]) {
      const snap = d === 0 && j % 2
      add(beat + d, snap ? 0.15 : 0.058, (s) => {
        seed = (seed * 16807) % 2147483647
        return (seed / 1073741824 - 1) * (snap ? 0.14 : 0.055) * Math.exp(-(snap ? 24 : 62) * s)
      })
    }
    for (let k = 0; k < 2; k++) {
      const f = note(chord[[2, 4, 3, 5, 4, 2, 3, 4][(j * 2 + k) % 8]] + (j >= 16 && j < 24 ? 12 : 0))
      for (const [delay, gain] of [
        [0, 0.13],
        [0.375, 0.037],
      ])
        add(
          beat + k * 0.25 + delay,
          0.64,
          (s) => gain * Math.exp(-6 * s) * (Math.sin(pi * f * s) + 0.26 * Math.sin(pi * 2.002 * f * s)),
        )
    }
    if (j % 4 === 0)
      for (const pitch of chord.slice(2)) {
        const f = note(pitch)
        add(
          beat,
          2,
          (s) =>
            0.037 * Math.min(1, s * 4) * (Math.sin(pi * f * s) + Math.sin(pi * f * 1.004 * s)) * (1 - s / 2),
        )
      }
  }
  for (let i = 0; i < data.length; i++) data[i] = Math.tanh(data[i]) * Math.min(1, (data.length - i) / 7000)
  return out
}
function draw(second) {
  const w = canvas.width,
    h = canvas.height,
    n = Math.min(3, Math.floor(second / 4)),
    u = second % 4
  const pulse = Math.exp(-6 * (second % 0.5))
  g.setTransform(1, 0, 0, 1, 0, 0)
  g.clearRect(0, 0, w, h)
  g.translate(w / 2, h / 2)
  g.scale(h / 320, h / 320)
  g.lineWidth = 1.35
  for (let i = 0; i < 40; i++) {
    const a = i / 40
    g.strokeStyle = i % 7 === 0 ? '#fff0c9' : i % 2 ? '#fe511d' : '#fe823c'
    g.globalAlpha = 0.26 + 0.74 * (1 - a)
    g.beginPath()
    if (n === 0) {
      g.save()
      g.rotate(u * 0.57 + a * 1.4)
      g.ellipse(0, 0, 55 + 105 * a + 18 * pulse, 48 + 40 * a + 16 * Math.cos(u * 3 + a * 5), 0, 0, pi)
      g.restore()
    } else if (n === 1) {
      for (let x = -460; x <= 460; x += 3) {
        const y =
          (a - 0.5) * 100 +
          (62 + 25 * pulse) * Math.sin(x * 0.021 - u * 5 + a * 6) * Math.exp((-x * x) / 42000)
        g.lineTo(x, y)
      }
    } else if (n === 2) {
      for (let j = 0; j < 6; j++) {
        const angle = i * 2.39 + j * 0.75 + u * 0.15,
          r = 15 + ((a * 3.7 + u * 0.7 + j * 0.31) % 1) ** 2 * 410
        g.moveTo(r * Math.cos(angle), r * Math.sin(angle))
        g.lineTo((r * 1.15 + 5 + pulse * 9) * Math.cos(angle), (r * 1.15 + 5 + pulse * 9) * Math.sin(angle))
      }
    } else {
      g.save()
      g.rotate(a * 3 + u)
      g.ellipse(0, 0, (16 + 124 * a + 12 * pulse) * (1 - 0.12 * u), 46 + 45 * a, 0, 0, pi)
      g.restore()
    }
    g.stroke()
  }
  g.globalAlpha = 1
  if (n === 3 && second > 15.5) {
    g.fillStyle = 'rgba(7,7,7,' + Math.min(1, (second - 15.5) * 2) + ')'
    g.fillRect(-1000, -200, 2000, 400)
  }
}
function paint() {
  const n = Math.min(3, Math.floor(t / 4))
  if (previous !== n) {
    cuts.forEach((b, i) => b.setAttribute('aria-pressed', i === n))
    $('#name').textContent = titles[n]
    $('#frame').textContent = '0' + (n + 1) + ' / 04'
    previous = n
  }
  $('#clock').textContent = '00:' + String(Math.floor(t)).padStart(2, '0')
  seek.value = t
  bars.forEach((b, i) => b.classList.toggle('on', i < t * 8))
  draw(reduce.matches ? n * 4 + 0.2 : t)
}
function tick(now) {
  if (!running) return
  t = Math.min(16, Math.max(0, audio.currentTime - start))
  if (t >= 16) {
    pause()
    return
  }
  if (now - last >= 33) {
    paint()
    last = now
  }
  raf = requestAnimationFrame(tick)
}
function state(active) {
  running = active
  document.body.classList.toggle('playing', active)
  $('#toggle').textContent = active ? 'Ⅱ' : '▶'
  $('#toggle').setAttribute('aria-label', active ? '暂停样片' : '播放样片')
}
function pause() {
  cancelAnimationFrame(raf)
  if (source) {
    source.stop()
    source.disconnect()
    source = null
  }
  state(false)
  paint()
}
function play() {
  try {
    pause()
    if (t >= 16) t = 0
    audio ??= new AudioContext()
    audio.resume().catch(() => {
      pause()
      $('#name').textContent = '请启用声音'
    })
    buffer ??= compose(audio)
    source = audio.createBufferSource()
    source.buffer = buffer
    source.connect(audio.destination)
    start = audio.currentTime - t
    source.start(0, t)
    state(true)
    paint()
    raf = requestAnimationFrame(tick)
  } catch {
    pause()
    $('#name').textContent = '此浏览器无法播放'
  }
}
$('#toggle').onclick = () => (running ? pause() : play())
$('#listen').onclick = () => {
  if (!running) play()
}
let resume = false
seek.oninput = () => {
  if (running) {
    pauseAfterSeek()
  }
  t = +seek.value
  paint()
}
function pauseAfterSeek() {
  const value = seek.value
  resume = true
  pause()
  seek.value = value
}
seek.onchange = () => {
  if (resume && t < 16) play()
  resume = false
}
cuts.forEach(
  (b, i) =>
    (b.onclick = () => {
      t = i * 4
      if (running) play()
      else paint()
    }),
)
window.addEventListener('pagehide', pause)
document.addEventListener('visibilitychange', () => {
  if (document.hidden && running) pause()
})
new ResizeObserver(() => {
  canvas.width = Math.min(1800, canvas.clientWidth * 1.5)
  canvas.height = Math.min(650, canvas.clientHeight * 1.5)
  paint()
}).observe(canvas)
for (const b of document.querySelectorAll('[data-copy]')) {
  const label = b.textContent
  b.onclick = async () => {
    const el = document.getElementById(b.dataset.copy)
    try {
      await navigator.clipboard.writeText(el.textContent.trim())
      b.textContent = '已复制 ✓'
    } catch {
      getSelection().selectAllChildren(el)
      b.textContent = '请手动复制'
    }
    setTimeout(() => (b.textContent = label), 1800)
  }
}
paint()

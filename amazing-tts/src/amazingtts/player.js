(() => {
  const player = document.querySelector('#player');
  if (!player) return;
  const audio = player.querySelector('audio');
  const chapter = player.querySelector('#jump');
  const mode = player.querySelector('#mode');
  const message = player.querySelector('output');
  const key = 'amazingtts:' + player.dataset.book;
  const tracks = JSON.parse(player.dataset.tracks);
  let index = 0, ready = false;
  function save() {
    if (!ready) return;
    try {
      localStorage.setItem(key, JSON.stringify([tracks[index][1], audio.currentTime, mode.value]));
    } catch { message.textContent = 'Browser storage unavailable. Position will not be saved.'; }
  }
  function load(next, time, play) {
    ready = false;
    audio.pause();
    index = next;
    const [number, beat, cast, narrator] = tracks[index];
    chapter.value = number;
    const missing = mode.value === 'cast' ? !cast : !narrator;
    if (missing) {
      audio.removeAttribute('src');
      audio.load();
      message.textContent = 'Missing ' + mode.value + ' clip in chapter ' + number + '. Render this chapter and refresh.';
      return;
    }
    message.textContent = 'Chapter ' + number + ' · Clip ' + (index + 1) + ' of ' + tracks.length;
    audio.onloadedmetadata = () => {
      audio.currentTime = Math.min(time, Math.max(0, audio.duration - 0.05));
      ready = true;
      save();
    };
    audio.src = 'clip/' + beat + '/' + mode.value;
    if (play) audio.play().catch(() => {
      if (!audio.error) message.textContent = 'Press play to continue.';
    });
  }
  audio.onerror = () => { message.textContent = 'Clip unavailable. Check the cache or render again.'; };
  audio.ontimeupdate = save;
  audio.onpause = save;
  window.addEventListener('pagehide', save);
  audio.onended = () => {
    if (index + 1 < tracks.length) load(index + 1, 0, true);
    else { ready = false; message.textContent = 'Book complete.'; try { localStorage.removeItem(key); } catch {} }
  };
  chapter.onchange = () => load(tracks.findIndex(t => t[0] === Number(chapter.value)), 0, !audio.paused);
  mode.onchange = () => load(index, 0, !audio.paused);
  let saved;
  try { saved = JSON.parse(localStorage.getItem(key)); } catch {}
  const last = tracks.findIndex(t => t[1] === saved?.[0]);
  if (last >= 0 && ['cast', 'narrator'].includes(saved[2])) mode.value = saved[2];
  else if (!tracks.some(t => t[2])) mode.value = 'narrator';
  load(Math.max(0, last), last >= 0 ? Number(saved[1]) || 0 : 0, false);
})();

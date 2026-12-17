(() => {
  'use strict';
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  const key = 'nc-motion';
  let choice = 'normal';
  try {
    const saved = localStorage.getItem(key);
    if (['normal', 'calm', 'off'].includes(saved)) choice = saved;
  } catch { /* Storage is optional. */ }

  function apply() {
    const mode = media.matches ? 'off' : choice;
    document.documentElement.dataset.motion = mode;
    if (mode !== 'normal') {
      document.getAnimations?.().forEach(animation => {
        if (animation.id === 'nc-feedback') animation.cancel();
      });
    }
    const hint = document.getElementById('motion-hint');
    if (!hint) return;
    document.querySelectorAll('#motion-options input').forEach(input => {
      input.checked = input.value === mode;
      input.disabled = media.matches;
    });
    hint.textContent = media.matches
      ? 'Эффекты отключены в настройках системы. Ваш выбор восстановится при включении анимации.'
      : mode === 'calm' ? 'Только короткие переходы цвета и прозрачности. Применяется сразу.'
      : 'Применяется сразу на этом устройстве.';
  }
  apply();
  media.addEventListener('change', apply);
  document.addEventListener('DOMContentLoaded', () => {
    apply();
    document.getElementById('motion-options').addEventListener('change', event => {
      choice = event.target.value;
      apply();
      try { localStorage.setItem(key, choice); }
      catch { document.getElementById('motion-hint').textContent = 'Выбор действует до закрытия приложения.'; }
    });
  });
})();

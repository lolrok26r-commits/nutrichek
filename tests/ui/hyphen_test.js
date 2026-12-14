/* Unit test of web/hyphen.js: a long Russian word may wrap only at a syllable break, never by letters.
   Run: node hyphen_test.js */
const H = require('../../web/hyphen.js');
const results = [];
const ok = (name, cond) => results.push((cond ? 'PASS ' : 'FAIL ') + name);
const show = (w) => H.hyphenateWord(w).replace(/\u00AD/g, '-');

ok('«обучающая» splits at syllables', show('обучающая') === 'обу-ча-ющая');
ok('«Системная» splits at syllables (capital kept)', show('Системная') === 'Сис-тем-ная');
ok('«нутрициология» splits at syllables', show('нутрициология').startsWith('нут-ри-ци-'));
ok('a consonant cluster is split after its first letter (нут-ри, тран-спор)', show('транспортироваться').startsWith('тран-спор-'));
ok('«й» stays with the vowel before it', show('майонезный').startsWith('май-'));
ok('a hard sign stays with the consonant before it (подъ-ем-ник, объ-яв-ле-ние)', show('подъемник') === 'подъ-ем-ник' && show('объявление') === 'объ-яв-ле-ние');
ok('short words are not touched (7 letters and fewer)', ['вещество', 'белок', 'витамин', 'жиры'].every((w) => H.hyphenateWord(w).replace(/\u00AD/g, '') === w) && H.hyphenateWord('витамин') === 'витамин');
ok('Latin and mixed words are not touched', H.hyphenate('elevenlabs/eleven-v4 transformation') === 'elevenlabs/eleven-v4 transformation');
ok('removing the soft hyphens gives back exactly the original', ['обучающая', 'Системная', 'нутрициология', 'мониторинговой', 'водорастворимыми'].every((w) => H.strip(H.hyphenateWord(w)) === w));
ok('a text keeps its spaces, punctuation and short words', H.strip(H.hyphenate('Это обучающая система, и она — нужная!')) === 'Это обучающая система, и она — нужная!');
const words = ['обучающая', 'Системная', 'нутрициология', 'мониторинговой', 'биохимии', 'витаминов', 'водорастворимыми', 'транспортироваться', 'холестерин', 'Конспект', 'объявление', 'пятиэтажный', 'подъемник', 'искусственный', 'электричество', 'государственный'];
ok('no piece is shorter than two letters (nothing like «о-» or «-я» on a line)', words.every((w) => H.hyphenateWord(w).split('\u00AD').every((p) => p.length >= 2)));
ok('no piece starts with ь, ъ or й', words.every((w) => H.hyphenateWord(w).split('\u00AD').slice(1).every((p) => !/^[ьъйЬЪЙ]/.test(p))));
ok('every piece has a vowel', words.every((w) => H.hyphenateWord(w).split('\u00AD').every((p) => /[аеёиоуыэюя]/i.test(p))));
ok('already hyphenated text is left alone (no double work)', (() => { const once = H.hyphenate('обучающая система'); return H.hyphenate(once) === once; })());
ok('null and empty are safe', H.hyphenate(null) === '' && H.hyphenate('') === '' && H.strip(undefined) === '');

console.log(results.join('\n'));
console.log(results.some((r) => r.startsWith('FAIL')) ? 'FAILED' : 'all passed');
process.exit(results.some((r) => r.startsWith('FAIL')) ? 1 : 0);

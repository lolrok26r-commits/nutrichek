/* Russian hyphenation. A long word is never broken by letters: it may wrap only at a syllable break, with a hyphen.
   The breaks are put in as soft hyphens (U+00AD): the browser uses one only when the word does not fit on the line.
   Rules used: a break goes before a single consonant (ма-ма) and after the first of several (нут-ри); «й» stays with
   the vowel before it (вой-на), «ь» and «ъ» with the consonant before them (пись-мо); no piece shorter than two
   letters is left at the start, at the end or between two breaks. Words shorter than eight letters are not touched.
   Works in the page (window.NutriHyphen) and in node (module.exports). */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.NutriHyphen = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  var SHY = '\u00AD';
  var VOWELS = 'аеёиоуыэюяАЕЁИОУЫЭЮЯ';
  var MIN_WORD = 8;
  var isVowel = function (c) { return VOWELS.indexOf(c) >= 0; };
  var isSoftSign = function (c) { return c === 'ь' || c === 'ъ' || c === 'Ь' || c === 'Ъ'; };
  var isJ = function (c) { return c === 'й' || c === 'Й'; };

  /* Positions i such that a break may be put between word[i - 1] and word[i]. */
  function breakPoints(word) {
    var vowels = [], i;
    for (i = 0; i < word.length; i++) if (isVowel(word.charAt(i))) vowels.push(i);
    var cuts = [];
    for (var k = 1; k < vowels.length; k++) {
      var a = vowels[k - 1], b = vowels[k], p = a + 1, cut;
      if (b - a === 1) { cuts.push(b); continue; }              // two vowels in a row: between them
      if (isJ(word.charAt(p))) p++;                              // «й» after a vowel stays with it
      var rest = b - p;
      if (rest <= 0) cut = b;
      else if (rest === 1) cut = p;                              // one consonant goes to the next syllable
      else {
        cut = p + 1;                                             // after the first consonant of a cluster...
        while (cut < b && isSoftSign(word.charAt(cut))) cut++;   // ...together with a following ь / ъ
      }
      cuts.push(cut);
    }
    var kept = [], prev = 0;
    cuts.forEach(function (c) { if (c - prev >= 2 && word.length - c >= 2) { kept.push(c); prev = c; } });
    while (kept.length && word.length - kept[kept.length - 1] < 2) kept.pop();
    return kept;
  }
  function hyphenateWord(word) {
    if (word.length < MIN_WORD || word.indexOf(SHY) >= 0) return word;
    var cuts = breakPoints(word), out = '', prev = 0;
    cuts.forEach(function (c) { out += word.slice(prev, c) + SHY; prev = c; });
    return out + word.slice(prev);
  }
  /* Every long Russian word of a text gets its break points. Other words stay as they are. */
  function hyphenate(text) {
    return String(text == null ? '' : text).replace(/[А-Яа-яЁё]{8,}/g, hyphenateWord);
  }
  function strip(text) { return String(text == null ? '' : text).replace(/\u00AD/g, ''); }
  return { SHY: SHY, hyphenate: hyphenate, hyphenateWord: hyphenateWord, breakPoints: breakPoints, strip: strip };
}));

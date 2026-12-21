/* author Red */
/* TypeRed — Markdown Reader & Editor v0.9.2 — 事件委托版 */
/* 使用事件委托支持动态加载的内容块 */

(function() {
  'use strict';

  // #260828 Red 0.8.0 尊重系统「减少动态效果」
  var reduceMotion = window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var scrollOpts = reduceMotion ? {behavior: 'auto'} : {behavior: 'smooth'};

  var toc = document.getElementById('toc');
  var content = document.getElementById('content');

  function target(id) {
    return document.getElementById(id) || document.getElementsByName(id)[0];
  }
  window.typeRedJump = function(id, options) {
    const slug = id.toLowerCase().replace(/[^\p{L}\p{N}_]+/gu, '-').replace(/^-|-$/g, '');
    if (!target(id) && !target(slug)) window.typeRedLoadTarget?.(id, slug);
    const el = target(id) || target(slug);
    if (el) el.scrollIntoView(options || {behavior: 'instant'});
  };

  // 目录、正文中的同页引用和脚注走同一套定位逻辑。
  document.addEventListener('click', function(e) {
    if (e.defaultPrevented) return;
    var a = e.target.closest('a[href^="#"]');
    if (!a) return;
    e.preventDefault();
    var id = a.getAttribute('href').slice(1);
    try { id = decodeURIComponent(id); } catch (_) {}
    if (id) window.typeRedJump(id, scrollOpts);
    else window.scrollTo(0, 0);
  });

  // 块与源文件行的对应关系同时用于分屏、书签和进度恢复。
  let editorTarget = null;
  function nearest(blocks, before) {
    let lo = 0, hi = blocks.length;
    while (lo + 1 < hi) {
      const mid = (lo + hi) >> 1;
      if (before(blocks[mid])) lo = mid;
      else hi = mid;
    }
    return blocks[lo];
  }
  function topBlock() {
    return nearest(content.querySelectorAll('[data-source-line]'), el => el.getBoundingClientRect().top <= 2);
  }
  window.typeRedReadingPosition = function() {
    if (scrollY < 2) return '';
    const rect = content.getBoundingClientRect();
    const column = Math.min(innerWidth - 1, rect.left + rect.width / 2);
    for (const row of [2, 28, 64]) {
      const node = document.elementFromPoint(column, row)?.closest('[data-source-line]');
      if (node && content.contains(node))
        return node.dataset.sourceLine + ':' + (-Math.round(node.getBoundingClientRect().top));
    }
    return '';
  };
  window.typeRedScrollToLine = function(line, offset) {
    window.typeRedLoadThrough?.(line + 1);
    const el = nearest(content.querySelectorAll('[data-source-line]'), node => +node.dataset.sourceLine <= line);
    if (!el) return;
    if (line || offset) {
      el.scrollIntoView({block: 'start', behavior: 'instant'});
      if (offset) window.scrollBy(0, offset);
    } else window.scrollTo(0, 0);
    editorTarget = offset === undefined ? scrollY : null;
  };
  window.typeRedSection = function() {
    const headings = content.querySelectorAll('h2[id],h3[id],h4[id]');
    if (!headings.length) return '';
    if (scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - 2)
      return headings[headings.length - 1].id;
    return nearest(headings, h => h.getBoundingClientRect().top <= 72).id;
  };
  window.typeRedTopLine = function(explicit) {
    if (!explicit && editorTarget !== null && Math.abs(editorTarget - scrollY) < 2) return -1;
    if (!explicit) editorTarget = null;
    return scrollY < 2 ? 0 : Number(topBlock()?.dataset.sourceLine || 0);
  };
  window.typeRedProgress = function(totalLines) {
    if (scrollY < 2) return 0;
    const extent = Math.max(1, document.documentElement.scrollHeight - innerHeight);
    const hint = document.getElementById('content-loading');
    if (scrollY >= extent - 2 && (!hint || !hint.offsetHeight)) return 100;
    const fraction = hint ? window.typeRedTopLine(true) / totalLines : scrollY / extent;
    return Math.max(0, Math.min(99, Math.round(fraction * 100)));
  };

  // 超长文档在第一次查找时建立文本索引，避免布局所有屏外节点。
  (function() {
    let index = null, matches = [], current = 0, previous = '', exact = false;
    function makeIndex() {
      const parts = [], starts = [], nodes = [];
      let offset = 0;
      function walk(node) {
        if (node.nodeType === Node.TEXT_NODE) {
          if (!node.length) return;
          starts.push(offset);
          nodes.push(node);
          parts.push(node.data);
          offset += node.length;
          return;
        }
        if (node.nodeType !== Node.ELEMENT_NODE ||
            node.matches('script,style,template,[hidden],.headerlink,.code-copy')) return;
        const block = /^(P|DIV|PRE|BR|LI|TD|TH|H[1-6]|BLOCKQUOTE|HR)$/.test(node.tagName);
        if (block) { parts.push('\n'); offset++; }
        node.childNodes.forEach(walk);
        if (block) { parts.push('\n'); offset++; }
      }
      walk(content);
      function point(pos) {
        let lo = 0, hi = starts.length;
        while (lo + 1 < hi) {
          const mid = (lo + hi) >> 1;
          if (starts[mid] <= pos) lo = mid;
          else hi = mid;
        }
        return [nodes[lo], pos - starts[lo]];
      }
      return {text: parts.join(''), point};
    }
    window.typeRedClearSearch = function() {
      CSS.highlights?.delete('typered-hit');
      previous = '';
      matches = [];
    };
    window.typeRedFind = function(query, sensitive, direction) {
      if (!query) { window.typeRedClearSearch(); return ''; }
      if (!window.typeRedLong || !CSS.highlights) {
        window.typeRedLoadAll?.();
        return '';
      }
      if (!index) {
        window.typeRedLoadAll();
        index = makeIndex();
      }
      if (query !== previous || exact !== sensitive) {
        window.typeRedClearSearch();
        previous = query;
        exact = sensitive;
        const pattern = new RegExp(query.replace(/[.*+?^\x24{}()|[\]\\]/g, '\\$&'), sensitive ? 'g' : 'gi');
        let hit;
        while ((hit = pattern.exec(index.text))) matches.push(hit.index);
        current = direction < 0 ? matches.length - 1 : 0;
      } else if (matches.length) {
        current = (current + direction + matches.length) % matches.length;
      }
      if (!matches.length) return '无匹配';
      const pos = matches[current];
      const start = index.point(pos), end = index.point(pos + query.length - 1);
      const range = new Range();
      range.setStart(start[0], start[1]);
      range.setEnd(end[0], end[1] + 1);
      CSS.highlights.set('typered-hit', new Highlight(range));
      start[0].parentElement.scrollIntoView({block: 'center', behavior: 'instant'});
      window.scrollBy(0, range.getBoundingClientRect().top - innerHeight / 2);
      return (current + 1) + '/' + matches.length;
    };
  })();


  // ── TOC 当前标题高亮（IntersectionObserver，覆盖分块后插入的标题） ──
  (function() {
    var tocLinks = toc ? toc.querySelectorAll('a[href^="#"]') : [];
    if (!tocLinks.length) return;
    var linkById = {};
    tocLinks.forEach(function(a) {
      var id = a.getAttribute('href').replace(/.*#/, '');
      linkById[id] = a;
    });
    var activeLink = null;
    function activate(link) {
      if (activeLink === link) return;
      if (activeLink) activeLink.classList.remove('active');
      activeLink = link;
      if (link) link.classList.add('active');
    }
    var observer = new IntersectionObserver(function(entries) {
      entries.forEach(function(entry) {
        if (entry.isIntersecting) activate(linkById[entry.target.id]);
      });
    }, {rootMargin: '-64px 0px -60% 0px'});
    function watch(el) {
      if (el.__tocObserved || !linkById[el.id]) return;
      el.__tocObserved = true;
      observer.observe(el);
    }
    var HEADING_SEL = '#content h1, #content h2, #content h3, #content h4, #content h5, #content h6';
    function watchAll() {
      document.querySelectorAll(HEADING_SEL).forEach(watch);
    }
    watchAll();
    //260930 Red 分块加载会陆续插入标题，用 MutationObserver 补挂观察器
    if (content) {
      new MutationObserver(watchAll).observe(content, {childList: true, subtree: true});
    }
  })();

  // ── TOC 拖拽调整宽度 ──
  (function() {
    var handle = document.getElementById('toc-resize');
    if (!handle) return;
    var dragging = false, startX = 0, startW = 0;
    handle.addEventListener('mousedown', function(e) {
      dragging = true; startX = e.clientX; startW = toc.offsetWidth;
      handle.classList.add('dragging');
      document.body.style.userSelect = 'none';
      e.preventDefault();
    });
    document.addEventListener('mousemove', function(e) {
      if (!dragging) return;
      var w = Math.max(120, Math.min(480, startW + e.clientX - startX));
      toc.style.width = w + 'px';
      toc.style.minWidth = w + 'px';
    });
    document.addEventListener('mouseup', function() {
      if (!dragging) return;
      dragging = false;
      handle.classList.remove('dragging');
      document.body.style.userSelect = '';
    });
  })();

  // ── 图片点击放大遮罩层（事件委托） ──
  (function() {
    var overlay = document.createElement('div');
    overlay.id = 'img-overlay';
    overlay.innerHTML =
      '<button class="img-close" type="button" aria-label="关闭">&times;</button>' +
      '<img alt="" draggable="false">' +
      '<div class="img-tools" role="group" aria-label="图片缩放">' +
      '<button type="button" data-action="out" aria-label="缩小">−</button>' +
      '<output aria-live="polite"></output>' +
      '<button type="button" data-action="in" aria-label="放大">+</button>' +
      '<button type="button" data-action="actual" title="查看原始尺寸">1:1</button>' +
      '<button type="button" data-action="fit" title="双击图片还原">适应窗口</button></div>';
    document.body.appendChild(overlay);
    const preview = overlay.querySelector('img');
    const tools = overlay.querySelector('.img-tools');
    const percent = tools.querySelector('output');
    const error = document.createElement('span');
    error.textContent = '无法加载图片，点击关闭';
    error.hidden = true;
    overlay.appendChild(error);
    let scale = 1, x = 0, y = 0, drag = null;

    function fitted() {
      return preview.naturalWidth ? preview.offsetWidth / preview.naturalWidth : 1;
    }
    function paint() {
      const limitX = Math.max(0, (preview.offsetWidth * scale - innerWidth) / 2 + 32);
      const limitY = Math.max(0, (preview.offsetHeight * scale - innerHeight) / 2 + 80);
      x = Math.max(-limitX, Math.min(x, limitX));
      y = Math.max(-limitY, Math.min(y, limitY));
      preview.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + scale + ')';
      preview.style.cursor = drag ? 'grabbing' : (limitX || limitY ? 'grab' : 'default');
      percent.textContent = Math.round(100 * fitted() * scale) + '%';
    }
    function fit() {
      drag = null;
      x = y = 0;
      scale = 1;
      paint();
    }
    function zoom(next, cx, cy) {
      if (!preview.naturalWidth || !preview.offsetWidth) return;
      next = Math.max(0.25, Math.min(next, Math.max(8, 2 / fitted())));
      x = cx - (cx - x) * next / scale;
      y = cy - (cy - y) * next / scale;
      scale = next;
      paint();
    }
    function closeImage() {
      drag = null;
      overlay.classList.remove('active');
      preview.removeAttribute('src');
    }
    overlay.addEventListener('click', function(e) {
      if (e.target === overlay || e.target === error || e.target.closest('.img-close')) closeImage();
      const action = e.target.dataset.action;
      if (action === 'fit') fit();
      if (action === 'actual') zoom(1 / fitted(), 0, 0);
      if (action === 'in') zoom(scale * 1.25, 0, 0);
      if (action === 'out') zoom(scale / 1.25, 0, 0);
    });
    overlay.addEventListener('wheel', function(e) {
      e.preventDefault();
      zoom(scale * Math.exp(-Math.sign(e.deltaY) * 0.2),
           e.clientX - innerWidth / 2, e.clientY - innerHeight / 2);
    }, {passive: false});
    preview.addEventListener('dblclick', fit);
    preview.addEventListener('pointerdown', function(e) {
      if (e.button !== 0) return;
      e.preventDefault();
      drag = {x: e.clientX - x, y: e.clientY - y, id: e.pointerId};
      preview.setPointerCapture(e.pointerId);
      paint();
    });
    preview.addEventListener('pointermove', function(e) {
      if (!drag || drag.id !== e.pointerId) return;
      x = e.clientX - drag.x;
      y = e.clientY - drag.y;
      paint();
    });
    preview.addEventListener('lostpointercapture', function() { drag = null; paint(); });
    window.addEventListener('resize', function() {
      if (overlay.classList.contains('active')) fit();
    });
    document.addEventListener('keydown', function(e) {
      if (e.key === 'Escape' && overlay.classList.contains('active')) closeImage();
    });
    preview.onerror = function() {
      if (!preview.hasAttribute('src')) return;
      preview.hidden = tools.hidden = true;
      error.hidden = false;
    };
    preview.onload = function() { tools.hidden = false; fit(); };
    window.typeRedImage = function(src, alt) {
      preview.hidden = false;
      tools.hidden = error.hidden = true;
      preview.alt = alt || '';
      overlay.classList.add('active');
      preview.src = src;
      fit();
    };
    function missingImage(img) {
      if (!(img instanceof HTMLImageElement) || img.hidden || !img.complete || img.naturalWidth) return;
      const label = document.createElement('span');
      label.className = 'image-fallback';
      label.textContent = img.alt || img.title || '未加载的图片';
      label.title = '图片未加载 · ' + (img.getAttribute('src') || '');
      img.hidden = true;
      img.after(label);
    }

    function imageLink(link) {
      return link && (link.href.startsWith('data:image/') || /\.(png|jpe?g|gif|webp|bmp|svg|ico|tiff?|avif)$/i.test(link.pathname));
    }
    function markImages(root) {
      root.querySelectorAll('img').forEach(missingImage);
      root.querySelectorAll('a[href]').forEach(function(a) {
        if (a.protocol === 'file:' && imageLink(a)) a.classList.add('image-link');
      });
    }
    if (content) {
      content.addEventListener('error', e => missingImage(e.target), true);
      markImages(content);
      new MutationObserver(function(records) {
        records.forEach(function(record) {
          record.addedNodes.forEach(function(node) {
            if (node.nodeType === 1) markImages(node);
          });
        });
      }).observe(content, {childList: true});

      content.addEventListener('click', function(e) {
        var img = e.target.closest('img');
        var link = e.target.closest('a[href]');
        var fullSize = imageLink(link);
        // 缩略图链接优先看原图。必须同时阻止外层链接默认导航。
        if (link && !fullSize) return;
        if (!img && !(fullSize && (link.protocol === 'file:' || link.protocol === 'data:'))) return;
        e.preventDefault();
        window.typeRedImage(fullSize ? link.href : img.src, img ? img.alt : link.textContent);
      });
    }
  })();
  // ── #260828 Red 0.8.0 代码块复制按钮（事件委托，兼容渐进加载） ──
  if (content) {
    content.addEventListener('click', function(e) {
      var btn = e.target.closest('.code-copy');
      if (!btn) return;
      e.stopPropagation();
      var box = btn.closest('.codehilite');
      var code = box && box.querySelector('pre code');
      if (!code) return;
      var text = code.textContent;
      var done = function() {
        btn.textContent = '已复制';
        btn.classList.add('copied');
        setTimeout(function() {
          btn.textContent = '复制';
          btn.classList.remove('copied');
        }, 1600);
      };
      var fallback = function() {
        // QWebEngineView 未授予 clipboard 权限时退回 execCommand
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand('copy'); done(); }
        catch (err) { btn.textContent = '失败'; setTimeout(function() { btn.textContent = '复制'; }, 1600); }
        document.body.removeChild(ta);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, fallback);
      } else {
        fallback();
      }
    });
  }

})();
/* author Red */
/* TypeRed — Markdown Reader & Editor v0.8.4 — 事件委托版 */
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
    if (!target(id)) window.typeRedLoadAll?.();
    var el = target(id) || target(id.toLowerCase().replace(/[^\p{L}\p{N}_]+/gu, '-').replace(/^-|-$/g, ''));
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
    overlay.innerHTML = '<button class="img-close" type="button" aria-label="关闭">&times;</button>' +
                        '<img src="" alt="">';
    overlay.addEventListener('click', function() {
      overlay.classList.remove('active');
    });
    document.body.appendChild(overlay);

    document.addEventListener('keydown', function(e) {
      if (e.key === 'Escape' && overlay.classList.contains('active')) {
        overlay.classList.remove('active');
      }
    });

    var preview = overlay.querySelector('img');
    var error = document.createElement('span');
    error.textContent = '无法加载图片，点击关闭';
    error.hidden = true;
    overlay.appendChild(error);
    preview.onerror = function() {
      preview.hidden = true;
      error.hidden = false;
    };
    window.typeRedImage = function(src, alt) {
      preview.hidden = false;
      error.hidden = true;
      preview.alt = alt || '';
      preview.src = src;
      overlay.classList.add('active');
    };

    function imageLink(link) {
      return link && /\.(png|jpe?g|gif|webp|bmp|svg|ico|tiff?|avif)$/i.test(link.pathname);
    }
    function markImages(root) {
      root.querySelectorAll('a[href]').forEach(function(a) {
        if (a.protocol === 'file:' && imageLink(a)) a.classList.add('image-link');
      });
    }
    if (content) {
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
        if (!img && !(fullSize && link.protocol === 'file:')) return;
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
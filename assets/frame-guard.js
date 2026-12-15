/* ============================================================================
   Clickjacking guard. Loaded synchronously from <head>, before the body is
   parsed, because the mitigation is "stay invisible until we know we are the
   top document".

   Why this file exists: GitHub Pages cannot send response headers, so the
   Content-Security-Policy ships as a meta tag in index.html, and a meta policy
   silently ignores frame-ancestors. X-Frame-Options cannot be sent either. That
   leaves the page frameable by any origin, which is the one gap the header
   deploy had and this one does not (see README, "Deploy").

   What it does:
     not framed  -> drop the fg-locked class on <html> and render normally
     framed      -> keep it locked (styles.css: html.fg-locked { display: none })
                    and try to take the top window to our own URL

   The hiding is not belt-and-braces styling, it is the control: a framed copy
   that cannot escape still renders nothing, so there is no UI to overlay. That
   is the property that has to survive, because the redirect often cannot happen:
   a parent that sandboxes us without allow-top-navigation blocks it, and modern
   Chrome blocks any cross-origin top navigation from a frame that has not
   received a user gesture ("Unsafe attempt to initiate navigation ... is neither
   same-origin with its target nor has it received a user gesture", observed
   against the live deploy). The assignment throws in the first case and logs
   that error in the second; both leave the frame blank, which is the point. The
   redirect still pays off for a same-origin parent and on older browsers.

   This is weaker than a header: it needs JavaScript, and a browser with
   scripting off runs the <noscript> fallback in index.html instead, which suits
   the no-JS visitor at the cost of dropping the guard. Header control on a host
   that can send one is the real fix. Until then this is monitored: the guard's
   presence in the served page is asserted by tests/test_clickjack.py and probed
   live by tools/check_live.sh.
   ========================================================================== */
(function () {
  'use strict';

  var root = document.documentElement;
  var framed = false;

  /* Reading window.top throws across origins in some browsers, and a thrown
     error here must be read as "framed", not as "safe". */
  try {
    framed = window.top !== window.self;
  } catch (err) {
    framed = true;
  }

  if (!framed) {
    root.className = root.className.replace(/(?:^|\s)fg-locked(?=\s|$)/, '');
    return;
  }

  /* Framed. Nothing is shown (the class stays). Try to break out; if the parent
     sandbox forbids it the throw is swallowed and the frame stays blank. */
  try {
    window.top.location.replace(window.self.location.href);
  } catch (err) {
    /* expected under sandbox="allow-scripts" without allow-top-navigation */
  }
}());

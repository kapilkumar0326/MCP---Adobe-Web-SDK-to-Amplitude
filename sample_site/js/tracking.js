function trackPageView(pageName) {
  alloy("sendEvent", {
    xdm: {
      eventType: "web.webpagedetails.pageViews",
      web: { webPageDetails: { name: pageName, URL: window.location.href } }
    }
  });
}

function trackAddToCart(product, qty) {
  alloy("sendEvent", {
    xdm: {
      eventType: "commerce.productListAdds",
      productListItems: [{ SKU: product.sku, name: product.name, quantity: qty }]
    }
  });
}

function trackNewsletterSignup(source) {
  alloy("sendEvent", {
    xdm: { eventType: "custom.newsletterSignup" },
    data: { signupSource: source }
  });
}
function trackSearch(term, count) {
  alloy("sendEvent", {
    xdm: { eventType: "searchPerformed" },
    data: { searchTerm: term, resultCount: count }
  });
}

function onLogin(user) {
  alloy("sendEvent", {
    xdm: {
      eventType: "userLogin",
      identityMap: { CRMID: [{ id: user.id, authenticatedState: "authenticated", primary: true }] }
    },
    data: { loginMethod: "password" }
  });
}

// Event name decided at runtime: the agent cannot know it, so it must flag it.
function trackCustom(evtName, payload) {
  alloy("sendEvent", { xdm: { eventType: evtName }, data: payload });
}

// Adobe Target personalization: no Amplitude SDK equivalent.
function loadPersonalization() {
  alloy("sendEvent", { renderDecisions: true, decisionScopes: ["homepage-banner"] });
}

function trackPromo(id) {
  alloy("sendEvent", { xdm: { eventType: "promo.interaction" }, data: { promoId: id } });
}
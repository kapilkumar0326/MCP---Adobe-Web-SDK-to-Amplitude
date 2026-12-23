import re

# 1. Known Adobe event types -> Amplitude event names (a plain lookup table)
EVENT_TYPES = {
    "web.webpagedetails.pageViews": "Page Viewed",
    "web.webinteraction.linkClicks": "Link Clicked",
    "commerce.productViews": "Product Viewed",
    "commerce.productListAdds": "Product Added",
    "commerce.productListRemoves": "Product Removed",
    "commerce.productListViews": "Cart Viewed",
    "commerce.productListOpens": "Cart Created",
    "commerce.checkouts": "Checkout Started",
    "commerce.purchases": "Order Completed",
}

# Verbs that must become past tense: Amplitude names are "Object Action"
PAST = {
    "signup": "Signed Up", "login": "Logged In", "search": "Searched",
    "subscribe": "Subscribed", "download": "Downloaded", "submit": "Submitted",
    "click": "Clicked", "view": "Viewed", "add": "Added", "remove": "Removed",
    "play": "Played", "share": "Shared", "save": "Saved",
}


# Words that end in "ed" but are not past tense
NOT_PAST = {"feed", "need", "seed", "speed", "embed", "breed", "bleed", "proceed",
            "succeed", "exceed", "indeed", "weed", "reed", "shed", "bed", "red"}


def to_snake(name):
    """signupSource -> signup_source"""
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()
    return re.sub(r"[^a-z0-9]+", "_", name).strip("_")


def suggest_event_name(event_type):
    """Return (amplitude_name, confidence 0-1). Low confidence = a human should check."""
    if event_type in EVENT_TYPES:
        return EVENT_TYPES[event_type], 0.95
    last = event_type.split(".")[-1]               # custom.newsletterSignup -> newsletterSignup
    words = to_snake(last).split("_")              # ["newsletter", "signup"]
    final = words[-1]
    if final.endswith("ed") and len(final) > 3 and final not in NOT_PAST:    # already past tense
        return " ".join(w.capitalize() for w in words), 0.9
    if final in PAST:
        obj = [w.capitalize() for w in words[:-1]]
        return " ".join(obj + [PAST[final]]), 0.8
    return " ".join(w.capitalize() for w in words), 0.4


# 2. Adobe field paths -> Amplitude property names
PATH_MAP = {
    "xdm.web.webPageDetails.name": "page_name",
    "xdm.web.webPageDetails.URL": "page_url",
    "xdm.web.webReferrer.URL": "referrer",
    "xdm.productListItems[].SKU": "product_id",
    "xdm.productListItems[].name": "product_name",
    "xdm.productListItems[].quantity": "quantity",
    "xdm.productListItems[].priceTotal": "price_total",
    "xdm.commerce.order.purchaseID": "order_id",
    "xdm.commerce.order.priceTotal": "revenue",
    "xdm.commerce.order.currencyCode": "currency",
}

# Fields we deliberately do not carry over
SKIP_PREFIXES = ("xdm.eventType", "xdm.timestamp", "xdm.identityMap")


def map_path(path):
    """Return the Amplitude property name for an Adobe field path, or None to skip it."""
    if path.startswith(SKIP_PREFIXES):
        return None
    if path in PATH_MAP:
        return PATH_MAP[path]
    if path.startswith("xdm.commerce.") and path.endswith(".value"):
        return None                                # Adobe counters like productViews.value = 1
    if path.startswith("data."):
        return to_snake(path[len("data."):])       # data.signupSource -> signup_source
    return to_snake(path.split(".")[-1])           # anything else: use the last part


# Adobe Data Layer "event" values we know -> Amplitude names
DATALAYER_EVENTS = {
    "pageView": ("Page Viewed", 0.95),
    "pageLoaded": ("Page Viewed", 0.8),
    "ctaClick": ("CTA Clicked", 0.9),
    "linkClick": ("Link Clicked", 0.9),
    "formSubmit": ("Form Submitted", 0.9),
    "formStart": ("Form Started", 0.9),
    "add-to-cart": ("Product Added", 0.9),
    "addToCart": ("Product Added", 0.9),
    "search": ("Searched", 0.8),
}


def suggest_datalayer_name(event):
    """Name for an adobeDataLayer {event: "..."} push: (amplitude_name, confidence)."""
    if event in DATALAYER_EVENTS:
        return DATALAYER_EVENTS[event]
    return suggest_event_name(event)

from migrator.xdm_map import suggest_event_name, map_path

for t in ["commerce.productListAdds", "custom.newsletterSignup", "searchPerformed", "userLogin", "foo.bar"]:
    print(t, "->", suggest_event_name(t))

for p in ["xdm.productListItems[].SKU", "data.signupSource", "xdm.eventType", "xdm.web.webPageDetails.name"]:
    print(p, "->", map_path(p))
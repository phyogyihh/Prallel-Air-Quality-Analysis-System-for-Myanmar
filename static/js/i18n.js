(function () {
    "use strict";

    var root = document.documentElement;
    var source = document.getElementById("airindx-i18n-data");
    var messages = {};

    if (source && source.textContent) {
        try {
            var parsed = JSON.parse(source.textContent);
            if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
                messages = parsed;
            }
        } catch (error) {
            messages = {};
        }
    }

    function translate(key) {
        return Object.prototype.hasOwnProperty.call(messages, key) ? messages[key] : key;
    }

    function applyStaticTranslations() {
        var nodes = document.querySelectorAll("[data-i18n]");
        Array.prototype.forEach.call(nodes, function (node) {
            var key = node.getAttribute("data-i18n");
            if (key && Object.prototype.hasOwnProperty.call(messages, key)) {
                node.textContent = messages[key];
            }
        });
    }

    window.AirIndxI18n = {
        locale: root.getAttribute("lang") || "en",
        t: translate,
        apply: applyStaticTranslations
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", applyStaticTranslations);
    } else {
        applyStaticTranslations();
    }
})();

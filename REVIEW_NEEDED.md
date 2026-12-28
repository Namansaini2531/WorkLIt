# Hindi Translations — Native Speaker Review Needed

All Hindi (`hi`) strings in [`locales/hi.json`](locales/hi.json) were generated for the Worklet RP-3 MVP and should be reviewed by a native Hindi speaker for natural phrasing, tone, and technical terminology before final hackathon presentation.

## Key Areas to Review

1. **Navigation & Actions** (`nav.*`, `action.*`):
   - `वर्कफ़्लो` (Workflow), `चेन` (Chain), `ट्रस्ट सेंटर` (Trust Center), `पूर्ववत करें (Undo)` (Undo).
2. **Risk & Consent Prompts** (`risk.*`, `consent.*`, `perm.*`):
   - Clarity of `उच्च-जोखिम कार्रवाई की पुष्टि` and `इसे पूर्ववत नहीं किया जा सकता`.
   - Confirm permission phrasing (`स्वीकृत फ़ोल्डरों के भीतर...`) reads clearly for students.
3. **Plain-Language Audit & Blocked Messages** (`audit.*`):
   - `audit.copied_file`: `'{source}' को '{destination}' में कॉपी किया गया।`
   - `audit.blocked_path_outside`: `रोका गया: एक फ़ाइल ने Worklet से स्वीकृत फ़ोल्डर के बाहर लिखवाने की कोशिश की।`
   - `audit.blocked_injection`: `रोका गया: '{source}' के भीतर संदिग्ध निर्देश पाए गए।`
   - `audit.missing_item`: `आवश्यक आइटम '{item}' उपलब्ध नहीं है। आपके विकल्प की प्रतीक्षा है: फ़ाइल चुनें, छोड़ें, या रोकें।`
   - `audit.skipped_placeholder`: `'{source}' को छोड़ा गया क्योंकि यह ऑनलाइन-केवल OneDrive प्लेसहोल्डर फ़ाइल है।`
4. **AI Untrusted Reason Label** (`audit.ai_reason_label`):
   - `AI द्वारा दिया गया कारण (अविश्वसनीय प्रदर्शन टेक्स्ट):`
5. **Rings Boundary Note** (`rings.boundary_note`):
   - `Rings एकीकरण केवल आंतरिक एडॉप्टर सीमा के रूप में आरक्षित है। अभी तक कोई सार्वजनिक Rings प्रारूप उपलब्ध नहीं है।`

## Verification

- Automated parity test in `tests/test_v2_features.py` verifies every key in `locales/en.json` exists in `locales/hi.json` and vice versa.
- Voice input (Bhashini) is **not implemented** in this MVP.

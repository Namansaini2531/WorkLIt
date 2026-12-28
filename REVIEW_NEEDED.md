# Hindi Translations — Review Status & Glossary

All approved Hindi (`hi`) terminology and phrasings below have been applied to [`locales/hi.json`](locales/hi.json).

## Approved Glossary

| English | Hindi |
|---|---|
| Workflow | कार्यप्रवाह |
| Chain | श्रृंखला |
| Trust Center | सुरक्षा एवं भरोसा केंद्र |
| Undo | पूर्ववत करें |
| Permission | अनुमति |
| Approved folders | स्वीकृत फ़ोल्डर |
| Risk | जोखिम |
| Audit Log | गतिविधि लॉग |
| Blocked | रोक दिया गया |
| Suspicious Instructions | संदिग्ध निर्देश |
| AI-generated | AI द्वारा तैयार किया गया |
| Online-only | केवल ऑनलाइन उपलब्ध |

## Reviewed Strings Applied

1. **Risk & Consent Prompts** (`risk.*`, `consent.*`, `perm.*`, `status.not_undoable`):
   - `risk.confirm_title`: `जोखिमपूर्ण कार्रवाई की पुष्टि करें`
   - `status.not_undoable`: `इस कार्रवाई को वापस नहीं लिया जा सकता।`
   - Permission scope phrasing: `केवल स्वीकृत फ़ोल्डरों में...`
2. **Plain-Language Audit & Blocked Messages** (`audit.*`):
   - `audit.copied_file`: `'{source}' को '{destination}' में कॉपी किया गया।`
   - `audit.blocked_path_outside`: `रोक दिया गया: एक फ़ाइल ने Worklet को स्वीकृत फ़ोल्डरों के बाहर डेटा लिखने का निर्देश दिया।`
   - `audit.blocked_injection`: `रोक दिया गया: '{source}' में संदिग्ध निर्देश पाए गए।`
   - `audit.missing_item`: `आवश्यक आइटम '{item}' उपलब्ध नहीं है। कृपया चुनें कि आगे क्या करना है: फ़ाइल चुनें, छोड़ें या प्रक्रिया रोकें।`
   - `audit.skipped_placeholder`: `'{source}' को छोड़ दिया गया क्योंकि यह OneDrive की ऐसी फ़ाइल है जो केवल ऑनलाइन उपलब्ध है और अभी डिवाइस पर डाउनलोड नहीं की गई है।`
3. **AI Untrusted Reason Label** (`audit.ai_reason_label`, `audit.fallback_label`):
   - `AI द्वारा दिया गया कारण (यह टेक्स्ट भरोसेमंद नहीं है):`
   - `नियम-आधारित मिलान (AI द्वारा तैयार किया गया नहीं)`
4. **Rings Boundary Note** (`rings.boundary_note`):
   - `Rings के साथ एकीकरण के लिए फिलहाल केवल आंतरिक एडॉप्टर इंटरफ़ेस निर्धारित किया गया है। अभी तक Rings का कोई सार्वजनिक इंटीग्रेशन प्रारूप उपलब्ध नहीं है।`

## Verification

- Automated parity test (`test_i18n_key_parity_and_bilingual_audit` in `tests/test_v2_features.py`) verifies every key in `locales/en.json` exists in `locales/hi.json` and vice versa.
- Voice input (Bhashini) is **not implemented** in this MVP.

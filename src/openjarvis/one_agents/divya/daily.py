"""No-spend daily Shloka mission creation.

Mission creation prepares reviewable text, music direction and visual briefs. It
never calls a provider, spends credits, renders, uploads or publishes.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from .core import Journal, STAGES, fingerprint, read, write
from .floor12 import BRAND, CHANNEL
from .providers import music_payload
from .songwriting import commission_fields
from .worker import lyrics_binding
from .shorts_delivery import enroll_on_create


FRIDAY_LAKSHMI_LYRICS = [
    "माँ लक्ष्मी आओ, दीप जलाओ।",
    "मन के आँगन ज्योति जगाओ।",
    "कमल चरण की शीतल छाया।",
    "हर मन में विश्वास जगाए।",
    "श्रम में धीरज, कर्म में निष्ठा।",
    "वाणी में मधुरता लाओ।",
    "लोभ मिटे, संतोष खिले।",
    "सच्ची समृद्धि घर में लाओ।",
    "अन्न का आदर, जल की रक्षा।",
    "सेवा का संकल्प जगाओ।",
    "दीन दुखी के संग खड़े हों।",
    "ऐसा निर्मल भाव सिखाओ।",
    "कमल खिले जब मन के भीतर।",
    "संशय का तम दूर हो जाए।",
    "सत्य, दया और श्रम की पूँजी।",
    "हर घर का उत्सव बन जाए।",
    "भोर सुनहरी, साँझ सुहानी।",
    "हर पल कृतज्ञता भर जाए।",
    "माँ लक्ष्मी की करुणा लेकर।",
    "जीवन शुभ पथ पर बढ़ जाए।",
    "सुख में विनय, दुख में साहस।",
    "मन में शुभ संकल्प जगाओ।",
    "माँ लक्ष्मी आओ, दीप जलाओ।",
    "मन के आँगन ज्योति जगाओ।",
]


LAKSHMI_SCENES = [
    "Serene canonical Lakshmi seated on a fully open pink lotus above a quiet lotus lake at blue hour.",
    "Close devotional portrait, calm compassionate expression, gold crown and red-gold sari, soft lamp bokeh.",
    "Wide lotus lake at dawn with Lakshmi centered, temple silhouette and warm sky reflected in water.",
    "Lakshmi beneath a carved temple arch, one hand in blessing, symmetrical oil lamps and marigolds.",
    "Medium portrait beside a luminous lotus pond, subtle gold particles and gentle rose petals.",
    "Wide palace courtyard at sunrise, rangoli and lamps leading toward the seated deity.",
    "Close view of blessing hand and lotus flower, face still visible and anatomically correct.",
    "Lakshmi seated in a quiet sanctum, warm diya light, deep crimson and antique gold palette.",
    "Moonlit lotus garden, silver-blue ambience with restrained warm gold rim light on Lakshmi.",
    "Temple steps with rows of lamps, Lakshmi framed at the top, respectful symmetrical composition.",
    "Canonical Lakshmi portrait with two white elephants in the distant background, no ritual action by deity.",
    "Lotus petals floating across a calm river, Lakshmi seated on the far bank in golden morning light.",
    "Close eyes-open portrait conveying compassion and serenity, clean negative space for captions.",
    "Wide rural harvest landscape at dawn, Lakshmi as a blessing presence, no coins or material excess.",
    "Family-free devotional still life of grain, water pot, lotus and lamps before a distant Lakshmi shrine.",
    "Lakshmi beside a temple pond at sunset, veena-like warm strings suggested through atmosphere only.",
    "Grand but uncluttered lotus mandala background with Lakshmi centered and subtle god rays.",
    "Side-profile devotional portrait, gold edge light, deep red drapery and soft floating petals.",
    "Wide festival courtyard with suspended lamps and Lakshmi seated beyond a clean central pathway.",
    "Lakshmi in a serene garden pavilion, lotus flowers and restrained morning mist.",
    "Close canonical portrait with warm smile, crisp eyes, natural skin texture and ornate but modest attire.",
    "Night temple exterior reflected in water, Lakshmi visible within the illuminated doorway.",
    "Final lifted tableau, Lakshmi on lotus with expanding warm light and rose-gold clouds.",
    "Closing prayer image, Lakshmi softly lit against a calm dark-blue background with one steady diya.",
]

LAKSHMI_AARTI = [
    "ॐ जय लक्ष्मी माता, मैया जय लक्ष्मी माता।",
    "तुमको निसिदिन सेवत, हर-विष्णु-धाता॥",
    "उमा, रमा, ब्रह्माणी, तुम ही जग-माता।",
    "सूर्य-चन्द्रमा ध्यावत, नारद ऋषि गाता॥",
    "दुर्गारूप निरंजनि, सुख-सम्पति दाता।",
    "जो कोई तुमको ध्यावत, ऋद्धि-सिद्धि-धन पाता॥",
    "तुम पाताल-निवासिनि, तुम ही शुभदाता।",
    "कर्म-प्रभाव-प्रकाशिनि, भवनिधि की त्राता॥",
    "जिस घर तुम रहती, तहँ सब सद्गुण आता।",
    "सब सम्भव हो जाता, मन नहिं घबराता॥",
    "तुम बिन यज्ञ न होते, वस्त्र न हो पाता।",
    "खान-पान का वैभव, सब तुमसे आता॥",
    "शुभ-गुण-मन्दिर सुन्दर, क्षीरोदधि-जाता।",
    "रत्न चतुर्दश तुम बिन, कोई नहिं पाता॥",
    "महालक्ष्मी जी की आरती, जो कोई नर गाता।",
    "उर आनन्द समाता, पाप उतर जाता॥",
]

LAKSHMI_AARTI_SOURCES = [
    "https://archive.org/ (Gita Press Shri Aarti Sangrah, code 0153, scanned edition)",
    "https://dailybhakti.app/aarti/om-jai-lakshmi-mata/",
    "https://jyotishjagat.com/library/om-jai-lakshmi-mata",
]


WEDNESDAY_GANESH_LYRICS = [
    "प्रथम पुकार में, गणपति आओ।",
    "सोए साहस को आज जगाओ।",
    "विघ्नों से हम डरें न स्वामी।",
    "सच्ची दिशा का दीप जलाओ।",
    "बुद्धि को निर्मल, वाणी मधुर हो।",
    "कर्म हमारे सच्चे, सुंदर हों।",
    "जल्दबाज़ मन धीरज सीखे।",
    "हर निर्णय में विवेक जगाओ।",
    "छोटा कदम भी आगे बढ़े तो।",
    "आशा का फिर अंकुर फूटे।",
    "हार मिली तो सीख सँजोएँ।",
    "फिर से उठने की शक्ति दिलाओ।",
    "मूषक संग तुम संदेश सुनाते।",
    "नम्र बने तो पथ खुल जाते।",
    "अहंकार की गाँठें खोलें।",
    "सेवा का सच्चा भाव जगाओ।",
    "मोदक जैसी मधुर हो मेहनत।",
    "फल से पहले कर्म की चाहत।",
    "लोभ नहीं, संतोष हमारा।",
    "मन में ऐसी रीति बसाओ।",
    "घर के मनमुटाव मिटें सब।",
    "मीठी बोली जोड़ सके मन।",
    "क्षमा, भरोसा, प्रेम बढ़े तो।",
    "हर आँगन उत्सव बन जाए।",
    "पढ़ने वाले मन को एकाग्र।",
    "श्रम करने वाले हाथ निरंतर।",
    "ज्ञान बने जब लोक-कल्याण।",
    "ऐसी उजली बुद्धि जगाओ।",
    "संकट आए, श्वास सँभालें।",
    "सत्य पकड़कर कदम बढ़ाएँ।",
    "भीतर बैठे डर से कह दें।",
    "गणपति नाम से हिम्मत पाएँ।",
    "भोर तुम्हारा स्मरण कराए।",
    "साँझ कृतज्ञता गीत सुनाए।",
    "दिन का हर शुभ कर्म तुम्हारे।",
    "चरणों में सम्मान चढ़ाए।",
    "गौरीसुत, मंगल के दाता।",
    "जन-जन का विश्वास बढ़ाओ।",
    "प्रथम पुकार का भाव सँजोकर।",
    "जीवन-पथ शुभ आज बनाओ।",
]


GANESH_SCENES = [
    "Canonical Lord Ganesha seated in a sunrise temple courtyard, warm blessing gesture and luminous arch.",
    "Close serene Ganesha portrait, compassionate eyes, gold crown, large natural ears and soft diya bokeh.",
    "Wide riverside temple at dawn with Ganesha shrine centered and marigold petals on the steps.",
    "Ganesha beneath an antique carved mandap, one blessing hand, modak bowl and restrained lamps.",
    "Side-profile devotional portrait with sapphire shadows, antique-gold rim light and clean caption space.",
    "Quiet study chamber blessed by a distant Ganesha presence, palm-leaf books and one steady lamp.",
    "Temple garden with red hibiscus, lotus pond and Ganesha seated beneath a flowering tree.",
    "Grand but uncluttered sanctum, symmetrical lamps, subtle god rays and deep vermilion drapery.",
    "Close view of Ganesha blessing hand and modak bowl while the complete face remains visible.",
    "Moonlit temple steps with a small respectful mouse companion near the foreground lamp.",
    "Wide village festival courtyard at blue hour, rangoli leading toward a luminous Ganesha shrine.",
    "Ganesha seated beside a calm lotus lake, morning mist and distant temple silhouette.",
    "Compassionate frontal portrait against a circular sacred motif, crisp eyes and clean negative space.",
    "Golden forest pavilion with Ganesha, soft falling petals and gentle sunbeams through leaves.",
    "Devotional still life of hibiscus, durva grass, modak and brass diya before a distant shrine.",
    "Temple corridor perspective with alternating lamps and Ganesha framed at the far arch.",
    "Ganesha in a peaceful mountain shrine at first light, warm clouds and restrained mist.",
    "Close devotional portrait with a single broken tusk clearly depicted and natural trunk curve.",
    "Festival evening with suspended lamps, flower strings and Ganesha as the single dominant subject.",
    "Quiet rain-washed courtyard reflecting temple lamps, Ganesha sheltered beneath a carved canopy.",
    "Wide sunrise tableau with devotees seen only as distant respectful silhouettes below the shrine.",
    "Ganesha seated on a lotus pedestal with expanding warm light and subtle floating gold particles.",
    "Final uplifted temple tableau, marigolds, diyas and a clear central path toward Ganesha.",
    "Closing prayer image of Ganesha softly lit against midnight blue with one steady diya.",
]


THURSDAY_VISHNU_HOOK = [
    "श्रीहरि, मेरे मन में अपना धाम बनाओ।",
    "भटकी हुई साँसों को सच्ची राह दिखाओ।",
    "चिंता की रातों में विश्वास जगाओ।",
    "नारायण नाम का उजियारा फैलाओ।",
]

THURSDAY_VISHNU_ANTARA_1 = [
    "जब मन थककर मौन हुआ, तुमने धीर बँधाया।",
    "सूनी आशा के आँगन में, नया सवेरा आया।",
    "सत्य की डोरी थाम चलूँ, छल का साथ न चाहूँ।",
    "सेवा को ही धर्म समझकर, सबके काम मैं आऊँ।",
]

THURSDAY_VISHNU_ANTARA_2 = [
    "शंख की ध्वनि कहती हमसे, जागो और सँवर जाओ।",
    "चक्र समय का समझ सिखाता, हर पल कर्म निभाओ।",
    "गदा हमें साहस देती, अन्यायों से लड़ना।",
    "कमल सिखाए कीचड़ में भी, निर्मल होकर बढ़ना।",
]

THURSDAY_VISHNU_ENDING = [
    "श्रीहरि, तेरे चरणों में हर चिंता आज उतारी।",
    "नाम तुम्हारा साथ रहे तो, जीवन की नैया तारी।",
]

THURSDAY_VISHNU_SCENES = [
    "Canonical four-armed Lord Vishnu standing beneath a luminous temple arch at sunrise, calm blessing gesture.",
    "Close serene Vishnu portrait, compassionate eyes, ornate crown and sapphire-gold rim light.",
    "Wide Vaikuntha lotus lake at dawn, Vishnu centered beneath a radiant celestial arch.",
    "Vishnu reclining peacefully on Sheshnag over the cosmic ocean, coherent traditional iconography.",
    "Temple devotees singing before a distant Vishnu murti; Vishnu does not perform his own worship.",
    "Close view of intact shankha and chakra with Vishnu's full calm face visible behind them.",
    "Garuda kneeling respectfully before standing Vishnu in a grand golden courtyard.",
    "Moonlit riverside Vishnu temple with floating diyas and deep sapphire reflections.",
    "Vishnu and Lakshmi seated respectfully together on Vaikuntha lotuses, balanced composition.",
    "Ancient stone corridor lined with brass lamps leading toward a softly illuminated Vishnu shrine.",
    "Cosmic Vishnu presence against an indigo star field with restrained antique-gold halo.",
    "Wide temple pond at sunrise, Vishnu reflected in still water amid open lotus flowers.",
    "Side-profile Vishnu portrait with clean dark-blue negative space and warm diya bokeh.",
    "Vishnu beneath a flowering kadamba tree, conch and lotus held naturally, calm pastoral dawn.",
    "Grand Vaikuntha tableau with Vishnu, Lakshmi and Garuda arranged in respectful visual hierarchy.",
    "Devotees offering flowers before a distant Vishnu shrine, natural hands and reverent expressions.",
    "Golden temple bells in foreground with Vishnu framed through a carved arch and soft god rays.",
    "Vishnu beside a sacred river at blue hour, upright Vaishnava iconography and lotus garland.",
    "Close compassionate Vishnu portrait with crisp eyes, natural skin and restrained jewelry detail.",
    "Wide village temple courtyard at dawn with saffron flags and Vishnu as the single dominant subject.",
    "Rain-washed temple exterior reflecting golden lamps, Vishnu sheltered beneath a carved canopy.",
    "Vishnu blessing a family of devotees from a respectful distance, coherent anatomy and gentle light.",
    "Final uplifting Vaikuntha tableau with expanding sapphire-and-gold light and drifting lotus petals.",
    "Closing prayer portrait of Vishnu beside one steady diya against an uncluttered midnight-blue background.",
]


TULSI_VIVAH_LYRICS = [
    "तुलसी मैया का आँगन आज, मंगल दीप सजाए।",
    "शालिग्राम संग शुभ मिलन पर, हरि का नाम सुनाए।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "भक्ति की सुगंध बहे घर-घर, प्रेम की ज्योति जगाए।",
    "वृंदावन की पावन बेला, बंसी मधुर बजाए।",
    "फूलों का मंडप मुस्काए, मन भी फूल चढ़ाए।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "सच्चे भाव की एक अंजलि, जीवन सफल बनाए।",
    "अहंकार का तम मिट जाए, सेवा राह दिखाए।",
    "दया, क्षमा और सत्य का दीपक, अंतर में जल जाए।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "हर दुख में विश्वास रहे, हर सुख विनय सिखाए।",
    "माता तुलसी की छाया में, मन को शांति मिले।",
    "श्रीहरि की करुणा बरसे तो, सूने सपने खिलें।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "नाम तुम्हारा लेते-लेते, मन के बंधन खुलें।",
    "मंगल ध्वनि से गूँजे द्वारे, शंख और शहनाई।",
    "भक्ति बनी है आज दुल्हनिया, प्रेम बना वरदाई।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "सबके जीवन में शुभता हो, यही प्रार्थना गाई।",
    "आँगन-आँगन मंगल गूँजे, मन का मैल मिटाए।",
    "कंठ-कंठ से नाम हरि का, मीठी तान सुनाए।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "कर्म बने जब सच्ची पूजा, हर दिन पर्व बन जाए।",
    "धरती, जल और जीव सभी में, हरि का रूप निहारे।",
    "तुलसी दल की कोमल छाया, थके हृदय को सँवारे।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "संतोषी मन की समृद्धि, जग का मोह उतारे।",
    "विपदा में भी धीरज रखना, श्रद्धा हमें सिखाए।",
    "भटके पथ पर हरि का सुमिरन, सच्ची राह दिखाए।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "टूटी आशा फिर से जागे, प्रेम गले लग जाए।",
    "एक सुर में जब भजन उठे तो, दूरी सभी मिटाए।",
    "छोटा-बड़ा न कोई रहे, हर जन शीश झुकाए।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "तुलसी-हरि के मंगल मिलन से, जग परिवार बन जाए।",
    "मंगल मिलन की यह पावन धुन, हर हृदय में समाए।",
    "तुलसी-शालिग्राम की महिमा, हरि से प्रीत बढ़ाए।",
    "हरी-हरी तुलसी, जय श्रीहरि।",
    "प्रेम और विश्वास की ज्योति, युग-युग तक जगमगाए।",
]


TULSI_VIVAH_SCENES = [
    "Sacred Tulsi plant in an ornate Vrindavan courtyard at dawn, marigold mandap and rows of warm diyas.",
    "Close devotional view of fresh Tulsi leaves with dew, gold temple bokeh and soft morning rays.",
    "Respectful Shaligram shrine beside a decorated Tulsi planter, flowers and lamps, no human hands visible.",
    "Wide festive temple courtyard prepared for Tulsi Vivah, floral canopy, rangoli and luminous lamps.",
    "Serene Krishna portrait with flute in Vrindavan, compassionate expression, peacock feather and blue-gold light.",
    "Tulsi mandap beneath flowering vines, shehnai players suggested as distant silhouettes, devotional not theatrical.",
    "Close brass diya and marigold garland beside the Tulsi altar, shallow depth of field.",
    "Moonlit Vrindavan garden with Tulsi centered and Krishna temple glowing in the distance.",
    "Temple women carrying flower baskets toward the mandap, modest festive attire, faces natural and respectful.",
    "Conch, manjira and flower petals arranged near a clean sacred altar, cinematic gold and emerald palette.",
    "Wide river ghat at sunrise with Tulsi planter and lamps, soft mist and distant temple bells.",
    "Canonical Vishnu presence in a luminous temple arch, calm blessing gesture, anatomically correct iconography.",
    "Tulsi leaves moving gently in a warm breeze, floating petals and subtle god rays.",
    "Festive courtyard filled with lamps and flower strings, central aisle leading to the Tulsi mandap.",
    "Close Krishna flute and peacock feather beside Tulsi leaves, rich sapphire and emerald lighting.",
    "Devotees singing kirtan around the decorated courtyard, joyful but reverent, natural hand anatomy.",
    "Sacred Shaligram and Tulsi composition under a floral canopy, symmetrical lamps and no deity performing puja.",
    "Vrindavan temple exterior at blue hour, warm windows, drifting petals and subtle festival lights.",
    "Close devotional Tulsi portrait with a small red bridal cloth and restrained traditional ornaments.",
    "Grand overhead view of floral rangoli surrounding the Tulsi mandap, clean geometry and glowing diyas.",
    "Serene Krishna and Radha seen respectfully in the distant temple garden, Tulsi prominent in foreground.",
    "Golden dawn breaking behind the Tulsi altar, petals lifting in the light and soft volumetric rays.",
    "Final celebratory courtyard tableau, Tulsi and Shaligram shrine centered, lamps, flowers and joyful kirtan atmosphere.",
    "Closing prayer image of one steady diya beside green Tulsi leaves against a calm midnight-blue background.",
]


RAVI_PRADOSH_SHIVA_LYRICS = [
    "प्रदोष की बेला में, शिव-नाम सुना दो।",
    "मन के अँधेरों में, विश्वास जगा दो।",
    "काशी के विश्वेश्वर, करुणा बरसाओ।",
    "भटके हुए मन को, सच्ची राह दिखाओ।",
    "गंगा की लहरों में, पावन स्वर बहता।",
    "हर-हर महादेव कहे, काशी का कण-कण।",
    "डमरू की धुन सुनकर, संशय सब खोए।",
    "भोले की नगरी में, सोया मन जागे।",
    "नीलकंठ महादेव, धीरज हमें देना।",
    "विष पीकर भी जग को, अमृत-सा सुख देना।",
    "क्रोध की अग्नि बुझाकर, करुणा सिखा दो।",
    "मन के हर विकार को, चरणों में मिटा दो।",
    "त्रिनेत्र की ज्योति से, सत्य हमें दिखता।",
    "चन्द्रमा-सा शीतल हो, हर बोल हमारा।",
    "नंदी की निष्ठा-सा, विश्वास अटल हो।",
    "सेवा से जीवन का, हर मार्ग सरल हो।",
    "कैलाश की चोटी-सा, संकल्प दृढ़ कर दो।",
    "मौन की गहराई में, अपना स्वर भर दो।",
    "गौरी-शंकर जैसा, सम्मान सिखाओ।",
    "घर-घर में प्रेम और, सद्भाव बढ़ाओ।",
    "बेलपत्र की खुशबू, आँगन में छाए।",
    "दीपों की पंक्ति से, आशा जगमगाए।",
    "जल की हर बूँद हमें, संयम सिखलाए।",
    "सच्ची श्रद्धा मन को, निर्मल कर जाए।",
    "दुख की घड़ी आए तो, साहस न खोएँ।",
    "सुख के उजाले में भी, विनम्र हम रहें।",
    "शिव का स्मरण हर पल, विवेक जगाए।",
    "कर्मों की राहों में, ईमान बढ़ाए।",
    "समय के महाकाल, भय दूर भगाओ।",
    "टूटी हुई आशा को, फिर से सजाओ।",
    "दीनों के सहचर हो, असहाय के स्वामी।",
    "सबके ही अंतर में, बसते हो अन्तर्यामी।",
    "भस्म की रेखा कहे, अभिमान मिटाना।",
    "रुद्राक्ष की माला कहे, मन को सँभालना।",
    "हर श्वास में नाम रहे, हर कर्म में पूजा।",
    "सत्य और दया से हो, जीवन की आराधना।",
    "प्रदोष की बेला में, शिव-नाम सुना दो।",
    "मन के अँधेरों में, विश्वास जगा दो।",
    "काशी के विश्वेश्वर, करुणा बरसाओ।",
    "हर-हर महादेव कहे, यह जीवन सारा।",
]


RAVI_PRADOSH_SHIVA_SCENES = [
    "Medium waist-up portrait of canonical Lord Shiva in serene meditation above the Ganga at Kashi during luminous blue hour; frame ends above the hips so no knees, legs, feet or toes are visible; Vishwanath temple silhouettes and antique-gold lamps.",
    "Close devotional portrait of clean-shaven Shiva, compassionate eyes, smooth face with no beard or moustache, crescent moon, flowing matted hair and subtle blue-gold rim light.",
    "Wide aerial view of Kashi ghats at dawn, hundreds of diyas, soft mist and the sacred river reflecting indigo and gold.",
    "Shiva standing calmly beside the Ganga, trident planted nearby, temple spires rising through morning fog.",
    "Ancient Vishwanath-inspired temple corridor with brass lamps, marigolds and a distant respectful Shiva presence.",
    "Close view of Shiva's damaru and trident against a storm-cleared sapphire sky, sacred objects intact and sharply detailed.",
    "Moonlit Kailash landscape with Shiva seated in meditation, silver snow and restrained golden god rays.",
    "Devotees offering water to a Shiva lingam at a Kashi temple, Shiva represented only as distant iconography and never worshipping himself.",
    "Serene Ganga aarti viewed from the river, priests and lamps in the distance, cinematic blue-gold reflections.",
    "Shiva as Neelkanth in a dignified close portrait, gentle blue throat glow and calm compassionate expression.",
    "Nandi seated faithfully before a luminous Shiva temple doorway, symmetrical lamps and drifting incense fog.",
    "Wide Kashi alley at early morning with flower stalls, bells and a glowing temple entrance, no modern signage.",
    "Shiva and Parvati seated together respectfully on Kailash, balanced composition and warm family devotion.",
    "Close devotional portrait of clean-shaven Shiva with soft ash markings, rudraksha beads, smooth jaw and natural detailed skin texture, no beard or moustache.",
    "Bel leaves and a copper water vessel arranged before a Shiva lingam, hands of devotees natural and anatomically correct.",
    "Cosmic Shiva silhouette beneath a star-filled indigo sky, subtle nebula and a radiant crescent moon.",
    "Temple bells in foreground with Shiva visible through a carved stone arch, volumetric morning rays and floating dust.",
    "Riverside meditation scene at sunset, Shiva in profile, orange lamps and blue water creating strong color contrast.",
    "Dramatic monsoon clouds opening above Kashi, golden sunlight illuminating the Vishwanath temple spires.",
    "Shiva blessing a diverse group of devotees from a respectful distance, natural faces and hands, no self-worship.",
    "Close image of flowing Ganga emerging from Shiva's matted hair, symbolic, elegant and anatomically coherent.",
    "A quiet cremation-ghat horizon interpreted respectfully as impermanence, distant lamps and peaceful moonlight, no graphic imagery.",
    "Grand final Kashi tableau with Shiva, the Ganga, temple spires, trident and thousands of lamps in cinematic sapphire and gold.",
    "Closing prayer image with Shiva's calm face beside one steady diya and clean dark-blue negative space.",
]


@enroll_on_create
def create_tulsi_vivah_mission(root: Path, *, day: date) -> dict:
    """Prepare an original, no-spend Tulsi Vivah production commission."""
    title = "तुलसी मैया संग शालिग्राम | Tulsi Vivah Bhajan 2026 | Shloka By Shloka"
    verses = [TULSI_VIVAH_LYRICS[index:index + 4] for index in range(0, 40, 4)]
    section_names = [
        "Immediate festive hook", "Vrindavan verse", "Inner devotion verse", "Grace verse",
        "Wedding celebration verse", "Community verse", "Sacred nature verse", "Faith verse",
        "Unity verse", "Closing blessing",
    ]
    section_styles = [
        "Female lead begins on beat one; soft shehnai answers only after the full line",
        "Bright female solo with bansuri and restrained dholak",
        "Lead remains forward; manjira marks the Keharwa pulse",
        "Gentle melodic lift with harmonium and flute between lines",
        "Dholak, manjira and restrained temple bells build festive energy",
        "Warm response chorus only on the explicitly written refrain",
        "Acoustic texture softens while the steady beat and vocal clarity remain",
        "Confident melodic rise without extra words or alaap",
        "Joyful ensemble supports the lead without covering consonants",
        "Complete the final written line, then use only a short instrumental resolution",
    ]
    section_rows = list(zip(section_names, verses, section_styles))
    sections = [
        {"name": name, "duration": 48, "lines": lines,
         "styles": [style, "92 BPM Keharwa 8-beat festive bhajan", "precise Hindi diction"]}
        for name, lines, style in section_rows
    ]
    bible = (
        "Original premium cinematic Tulsi Vivah devotional artwork, consistent Vrindavan temple world and respectful "
        "Hindu iconography. Emerald green, sapphire blue and antique gold palette, warm marigold accents, natural faces "
        "and anatomically correct hands. Tulsi remains a sacred plant or traditionally decorated altar; Krishna, Vishnu "
        "or Shaligram never worship themselves and no deity performs their own puja. No text, logo, watermark, collage, "
        "malformed fingers, duplicate people or cropped sacred objects. 16:9 landscape composed for safe 9:16 crops, "
        "cinematic depth, varied camera distance and distinct locations. "
    )
    scenes = [
        {"id": f"tulsi-{i:02d}", "image": f"images-quality-v2/quality-{i:02d}.png",
         "duration": 20, "reference_mode": "none" if i == 1 else "canonical",
         "prompt": bible + detail}
        for i, detail in enumerate(TULSI_VIVAH_SCENES, 1)
    ]
    mission_id = root.name
    mission = {
        "schema": "one.divya-mission/v2", "brand": BRAND, "agent_id": "naad",
        "head_agent": "helios", "floor_id": "12", "mission_id": mission_id,
        "production_date": day.isoformat(), "deity": "Tulsi-Vishnu", "preset": "KRISHNA_VRINDAVAN",
        "vocal_style": "female_devotional", "composition_type": "original_bhajan",
        "music_model": "music_v2_5", "title": title, "display_title": "तुलसी विवाह",
        "estimated_music_credits": 7198,
        "lyrics": TULSI_VIVAH_LYRICS,
        "strict_lyric_plan": True,
        "allowed_repeat_lines": ["हरी-हरी तुलसी, जय श्रीहरि।"],
        "text_origin": "Original Hindi devotional lyrics inspired by the Tulsi Vivah observance; not a scripture quotation",
        "scripture_sources": [], "text_review": "PENDING", "pronunciation_review": "PENDING",
        "requested_duration_seconds": 480, "sections": sections, "scenes": scenes,
        "music_direction": {
            "bpm": 92, "rhythm": "Keharwa, steady 8-beat festive wedding-bhajan groove",
            "melodic_language": "Bright Vrindavan folk-devotional contour with an immediately singable refrain",
            "vocal_delivery": "Clear female devotional lead from beat one, warm response chorus, exact Hindi words",
            "instruments": ["dholak", "manjira", "harmonium", "bansuri", "shehnai", "tanpura", "restrained temple bells"],
            "phrasing": "Complete one lyric line before instrumental answers; refrain may recur only at marked sections",
            "sync": "Resolve lyrical phrases on sam; Shorts begin with a complete vocal hook, never mid-instrumental",
            "avoid": "No long intro, no missing words, no endless refrain loop, no ad-libs, no EDM drop, no trailer drums",
        },
        "shorts_policy": "vocals_first_v1", "shorts": [], "channel_id": CHANNEL,
        "public_publish_authorized": False, "upload_authorized": False, "schedule_enabled": False,
    }
    config = {
        "lao_folder_id": "446427d7-5722-4d59-a487-8de321325cbc",
        "artifact_roots": ["E:/ONE-Suite/lao-robot/worker"],
        "edit_tools": "C:/Users/pc/Documents/LAO/yatra-edit",
        "uploader_script": "C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py",
        "voice_overrides": {}, "credential_asset": None,
        "oauth_refresh_file": "C:/Users/pc/.one/credentials/youtube/shloka-by-shloka/oauth-refresh.json", "channel_id": CHANNEL,
        "autonomy_policy_path": "E:/ONE-Suite/one-company/floors/floor_12_youtube_studio/shloka_autonomy.json",
        "daily_schedule": {"enabled": False},
    }
    request = music_payload(mission)
    write(root / "mission.json", mission)
    write(root / "config.json", config)
    write(root / "channel-binding.json", {"brand": BRAND, "channel_id": CHANNEL, "mission_id": mission_id})
    write(root / "review-package/music-request.json", request)
    write(root / "review-package/metadata-brief.json", {
        "keyword": "Tulsi Vivah Bhajan 2026",
        "description": "Original Hindi Tulsi Vivah bhajan for Tulsi Mata and Shaligram's sacred festival.",
        "tags": ["tulsi vivah bhajan 2026", "तुलसी विवाह भजन", "tulsi mata bhajan", "shaligram bhajan", "dev uthani ekadashi 2026", "krishna bhajan"],
    })
    write(root / "review-package/commission.json", {
        "duration_seconds": 480, "variants": 1, "paid_attempts_authorized": 0,
        "credit_quote": None, "automatic_paid_retry": False,
        "lyrics_review": "PENDING", "pronunciation_review": "PENDING", "publish": False,
    })
    write(root / "review-package/review-templates.json", {
        purpose: {"approved": False, "reviewer": None, "authorization_reference": None,
                  "binding_sha256": fingerprint(binding)}
        for purpose, binding in (("lyrics", lyrics_binding(mission)), ("music-spend-and-rights", request))
    })
    journal = Journal(root)
    journal.stage("TOPIC_SELECTION", {"mission_id": mission_id},
                  lambda: {"files": [str(root / "mission.json")], "deity": "Tulsi-Vishnu", "cost_usd": 0})
    for name in STAGES[1:]:
        journal.data["stages"].setdefault(name, {"status": "PENDING", "attempts": 0, "cost_usd": 0})
    journal.save()
    return {"status": "REVIEW_READY", "root": str(root), "mission": str(root / "mission.json"),
            "duration_seconds": 480, "paid_attempts_authorized": 0}


@enroll_on_create
def create_ravi_pradosh_shiva_mission(root: Path, *, day: date) -> dict:
    """Prepare today's original Kashi Vishwanath / Ravi Pradosh Shiva package."""
    root = Path(root).resolve()
    if (root / "mission.json").exists():
        return {"status": "existing", "root": str(root), "mission": str(root / "mission.json")}
    section_names = [
        "Immediate Pradosh hook", "Kashi awakening", "Neelkanth courage", "Sacred virtues",
        "Kailash resolve", "Lamp and offering", "Courage and humility", "Mahakal hope",
        "Inner worship", "Final Vishweshwara blessing",
    ]
    section_styles = [
        "Powerful male lead starts on beat one; complete the first couplet before any flute answer",
        "Warm harmonium and bansuri support a clear vocal-forward Kashi atmosphere",
        "Low male register with restrained chorus only after complete written lines",
        "Steady dholak and manjira; every consonant remains clear and uncovered",
        "Open melodic lift with tanpura and strings, no invented alaap syllables",
        "Temple bells appear only between completed lyric lines",
        "Intimate lead vocal over harmonium before the full Keharwa groove returns",
        "Confident melodic rise without speeding up or repeating unwritten words",
        "Deeply devotional ensemble, exact written order and no refrain loop",
        "Complete every final word, then a short damaru-and-bell resolution only",
    ]
    sections = []
    for index, (name, style) in enumerate(zip(section_names, section_styles)):
        lines = RAVI_PRADOSH_SHIVA_LYRICS[index * 4:(index + 1) * 4]
        sections.append({
            "name": name, "duration": 48, "lines": lines,
            "styles": [style, "82 BPM Keharwa 8-beat Shiva bhajan", "precise Hindi diction"],
        })
    bible = (
        "Premium cinematic Kashi Vishwanath Shiva devotional artwork with one consistent canonical Shiva identity. "
        "Compassionate youthful-serene clean-shaven face with absolutely no beard, moustache, stubble or facial hair; "
        "crescent moon, flowing matted hair, rudraksha, subtle blue throat, trident and "
        "damaru only where compositionally appropriate. Sapphire blue, antique gold and warm diya palette, natural "
        "faces and anatomically correct hands. Exactly two arms and two legs; no duplicated limbs, feet or toes, no "
        "foot above a calf, and every visible lower limb must connect naturally from hip to knee to ankle to one foot. "
        "Lord Shiva never worships himself or performs his own puja. No text, "
        "logo, watermark, collage, duplicate deity, malformed fingers, cropped sacred objects or modern brand signs. "
        "Each shot must be a genuinely distinct location, camera distance, pose and lighting setup. 16:9 landscape "
        "with safe 9:16 crop, cinematic depth, photoreal devotional illustration and controlled volumetric light. "
    )
    scenes = [
        {"id": f"shiva-{i:02d}", "image": f"images-quality-v2/quality-{i:02d}.png",
         "duration": 20, "reference_mode": "none" if i == 1 else "canonical",
         "prompt": bible + detail}
        for i, detail in enumerate(RAVI_PRADOSH_SHIVA_SCENES, 1)
    ]
    mission_id = root.name
    title = "प्रदोष की बेला में शिव | काशी विश्वनाथ भजन 2026 | Shloka By Shloka"
    mission = {
        "schema": "one.divya-mission/v2", "brand": BRAND, "agent_id": "naad",
        "head_agent": "helios", "floor_id": "12", "mission_id": mission_id,
        "production_date": day.isoformat(), "deity": "Shiva", "preset": "SHIVA_COSMIC",
        "vocal_style": "powerful_male", "composition_type": "original_bhajan",
        "music_model": "music_v2_5", "title": title, "display_title": "प्रदोष की बेला में शिव",
        "estimated_music_credits": 7200, "lyrics": RAVI_PRADOSH_SHIVA_LYRICS,
        "strict_lyric_plan": True,
        "allowed_repeat_lines": [
            "प्रदोष की बेला में, शिव-नाम सुना दो।",
            "मन के अँधेरों में, विश्वास जगा दो।",
            "काशी के विश्वेश्वर, करुणा बरसाओ।",
        ],
        "text_origin": "Original Hindi devotional lyrics for Ravi Pradosh and Kashi Vishwanath; not a scripture quotation",
        "scripture_sources": [], "text_review": "PENDING", "pronunciation_review": "PENDING",
        "requested_duration_seconds": 480, "sections": sections, "scenes": scenes,
        "music_direction": {
            "bpm": 82, "rhythm": "Keharwa, steady 8-beat devotional groove",
            "melodic_language": "Accessible Shiva-bhajan contour with a memorable immediate hook and Kashi temple atmosphere",
            "vocal_delivery": "Powerful warm Indian male devotional lead from beat one, clear Hindi diction, restrained response chorus",
            "instruments": ["tanpura", "harmonium", "dholak", "tabla", "manjira", "bansuri", "damaru", "restrained temple bells"],
            "phrasing": "Sing each four-line block exactly once; complete every word before instrumental answers",
            "sync": "Resolve each couplet on sam; Shorts start on complete vocal hooks and end on complete phrases",
            "avoid": "No long intro, missing or substituted words, invented lyrics, endless hook loop, spoken narration, EDM or excessive alaap",
        },
        "shorts_policy": "vocals_first_v1", "shorts": [], "channel_id": CHANNEL,
        "public_publish_authorized": False, "upload_authorized": False, "schedule_enabled": False,
    }
    config = {
        "lao_folder_id": "446427d7-5722-4d59-a487-8de321325cbc",
        "artifact_roots": ["E:/ONE-Suite/lao-robot/worker"],
        "edit_tools": "C:/Users/pc/Documents/LAO/yatra-edit",
        "uploader_script": "C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py",
        "voice_overrides": {}, "credential_asset": None,
        "oauth_refresh_file": "C:/Users/pc/.one/credentials/youtube/shloka-by-shloka/oauth-refresh.json", "channel_id": CHANNEL,
        "autonomy_policy_path": "E:/ONE-Suite/one-company/floors/floor_12_youtube_studio/shloka_autonomy.json",
        "daily_schedule": {"enabled": False},
    }
    request = music_payload(mission)
    write(root / "mission.json", mission)
    write(root / "config.json", config)
    write(root / "channel-binding.json", {"brand": BRAND, "channel_id": CHANNEL, "mission_id": mission_id})
    write(root / "review-package/music-request.json", request)
    write(root / "review-package/metadata-brief.json", {
        "keyword": "Pradosh Shiv Bhajan",
        "primary_keyword": "Pradosh Shiv Bhajan",
        "secondary_keywords": ["Kashi Vishwanath Bhajan", "Shiv Bhajan 2026", "Ravi Pradosh Vrat"],
        "description": "Original Hindi Shiva bhajan for Ravi Pradosh, Kashi Vishwanath devotion, prayer and meditation.",
        "tags": ["pradosh shiv bhajan", "प्रदोष शिव भजन", "kashi vishwanath bhajan", "shiv bhajan 2026", "ravi pradosh vrat", "mahadev bhajan", "har har mahadev"],
    })
    write(root / "review-package/thumbnail-brief.json", {
        "art": "images-quality-v2/quality-18.png",
        "title_lines": ["प्रदोष में", "शिव"],
        "subtitle": "8 मिनट का काशी विश्वनाथ भजन",
        "hooks": ["शिव-नाम सुना दो", "विश्वास जगा दो"],
        "style": "SHLOKA_GOLDEN_BLUE_V1",
        "composition": "Shiva on the left; clean sapphire-and-gold Kashi text-safe area on the right",
        "ctr_rules": [
            "large correct Hindi title", "no text over deity face or body",
            "no line or banner behind text", "mobile readability at 320x180",
            "single dominant subject", "no fake views or claims",
        ],
    })
    write(root / "review-package/commission.json", {
        "duration_seconds": 480, "variants": 1, "paid_attempts_authorized": 0,
        "credit_quote": 7200, "automatic_paid_retry": False,
        "lyrics_review": "PENDING", "pronunciation_review": "PENDING", "publish": False,
    })
    write(root / "review-package/review-templates.json", {
        purpose: {"approved": False, "reviewer": None, "authorization_reference": None,
                  "binding_sha256": fingerprint(binding)}
        for purpose, binding in (("lyrics", lyrics_binding(mission)), ("music-spend-and-rights", request))
    })
    journal = Journal(root)
    journal.stage("TOPIC_SELECTION", {"mission_id": mission_id},
                  lambda: {"files": [str(root / "mission.json")], "deity": "Shiva", "cost_usd": 0})
    for name in STAGES[1:]:
        journal.data["stages"].setdefault(name, {"status": "PENDING", "attempts": 0, "cost_usd": 0})
    journal.save()
    return {"status": "REVIEW_READY", "root": str(root), "mission": str(root / "mission.json"),
            "duration_seconds": 480, "estimated_music_credits": 7200, "paid_attempts_authorized": 0}


@enroll_on_create
def create_kartik_purnima_vishnu_mission(root: Path, *, day: date) -> dict:
    """Prepare a no-spend public-domain Vishnu Aarti for Kartik Purnima search demand."""
    root = Path(root).resolve()
    if (root / "mission.json").exists():
        return {"status": "existing", "root": str(root), "mission": str(root / "mission.json")}
    refrain = [
        "ॐ जय जगदीश हरे, स्वामी जय जगदीश हरे।",
        "भक्त जनों के संकट, दास जनों के संकट, क्षण में दूर करे॥",
    ]
    verses = [
        ["जो ध्यावे फल पावे, दुख बिनसे मन का।", "सुख-सम्पति घर आवे, कष्ट मिटे तन का॥"],
        ["मात-पिता तुम मेरे, शरण गहूँ मैं किसकी।", "तुम बिन और न दूजा, आस करूँ मैं जिसकी॥"],
        ["तुम पूरण परमात्मा, तुम अन्तर्यामी।", "पारब्रह्म परमेश्वर, तुम सबके स्वामी॥"],
        ["तुम करुणा के सागर, तुम पालनकर्ता।", "मैं मूरख खल कामी, कृपा करो भर्ता॥"],
        ["तुम हो एक अगोचर, सबके प्राणपति।", "किस विधि मिलूँ दयामय, तुमको मैं कुमति॥"],
        ["दीनबन्धु दुखहर्ता, ठाकुर तुम मेरे।", "अपने हाथ उठाओ, द्वार पड़ा तेरे॥"],
        ["विषय-विकार मिटाओ, पाप हरो देवा।", "श्रद्धा-भक्ति बढ़ाओ, सन्तन की सेवा॥"],
        ["तन-मन-धन सब है तेरा, स्वामी सब कुछ है तेरा।", "तेरा तुझको अर्पण, क्या लागे मेरा॥"],
    ]
    source_lyrics = refrain + [line for verse in verses for line in verse]
    rows = [("Immediate Aarti hook", refrain,
             "Lead and congregation begin in the first second; no instrumental-only intro")]
    rows.extend((f"Aarti verse {index}", verse + refrain,
                 "Clear warm male lead with a restrained mixed response chorus; sing every printed word once")
                for index, verse in enumerate(verses, 1))
    rows.append(("Closing refrain", refrain * 2,
                 "Complete the final refrain before a short temple-bell and reverb tail"))
    sections = [{"name": name, "duration": 48, "lines": lines,
                 "styles": [style, "82 BPM steady Keharwa 8-beat Aarti cycle", "precise Hindi diction"]}
                for name, lines, style in rows]
    lyrics = [line for section in sections for line in section["lines"]]
    scene_details = [
        "Canonical four-armed Lord Vishnu standing beneath a luminous temple arch, serene blessing gesture.",
        "Close devotional portrait of Vishnu with compassionate eyes, ornate crown and sapphire-gold rim light.",
        "Vishnu reclining peacefully on Sheshnag over the cosmic ocean, traditional iconography and coherent anatomy.",
        "Wide Dev Deepawali view of Kashi ghats with thousands of diyas reflected in the Ganga; no deity figure.",
        "Vishnu and Lakshmi seated respectfully together on Vaikuntha lotuses, neither deity worshipping themselves.",
        "Temple devotees performing Aarti before a distant Vishnu murti; Vishnu is not holding the ritual lamp.",
        "Close view of intact shankha and chakra with Vishnu's calm face visible behind them.",
        "Garuda kneeling respectfully before a standing Vishnu in a grand golden temple courtyard.",
        "Moonlit Kartik Purnima riverbank with floating diyas and a distant Vishnu temple silhouette.",
        "Vishnu blessing a diverse family of devotees from a respectful distance, natural hands and faces.",
        "Ancient stone corridor lined with brass lamps leading toward a softly illuminated Vishnu shrine.",
        "Cosmic Vishnu presence against a deep indigo star field with a restrained golden halo.",
        "Wide temple pond at sunrise, Vishnu reflected in still water amid lotus flowers.",
        "Side-profile Vishnu portrait, clean dark-blue negative space, warm diya bokeh and subtle god rays.",
        "Kartik Purnima deepdaan seen from above, symmetrical riverside lamp patterns and soft mist.",
        "Vishnu beneath a flowering kadamba tree, conch and lotus held naturally, calm pastoral dawn.",
        "Grand Vaikuntha tableau with Vishnu, Lakshmi, Garuda and luminous clouds in balanced composition.",
        "Devotees singing Aarti in a temple hall, cymbals and lamps, Vishnu murti framed in the background.",
        "Close devotional portrait with one blessing hand, facial identity consistent and all four arms coherent.",
        "Golden temple bells in foreground with Vishnu visible through a carved arch, floating dust in sun rays.",
        "Vishnu beside the sacred river at blue hour, upright trident-free Vaishnava iconography and lotus garland.",
        "A sea of lamps on Kashi ghats under the full moon, sapphire and antique-gold cinematic palette.",
        "Final lifted tableau of Vishnu above the Ganga with temple spires, full moon and radiant diyas.",
        "Closing prayer portrait of Vishnu beside one steady diya with uncluttered dark-blue background.",
    ]
    bible = (
        "Premium cinematic Kartik Purnima Vishnu devotional artwork with one consistent canonical Vishnu identity. "
        "Youthful-serene clean-shaven face, traditional gold crown, yellow pitambar, Vaijayanti mala, blue skin and "
        "exactly four anatomically coherent arms when Vishnu is visible; shankha, chakra, gada and lotus only in "
        "natural connected hands. No beard, moustache, duplicate limbs, detached feet, malformed fingers or mixed "
        "deity iconography. Vishnu never worships himself or performs his own Aarti. No text, logo, watermark or "
        "modern signs. 16:9 landscape with a safe 9:16 crop, photoreal devotional illustration, sapphire blue, "
        "antique gold and warm diya palette, controlled bloom and volumetric light. "
    )
    scenes = [{"id": f"vishnu-{index:02d}", "image": f"images-quality-v2/quality-{index:02d}.png",
               "duration": 20, "reference_mode": "none" if index == 1 else "canonical",
               "prompt": bible + detail}
              for index, detail in enumerate(scene_details, 1)]
    mission_id = root.name
    mission = {
        "schema": "one.divya-mission/v2", "brand": BRAND, "agent_id": "naad",
        "head_agent": "helios", "floor_id": "12", "mission_id": mission_id,
        "production_date": day.isoformat(), "deity": "Vishnu", "preset": "KRISHNA_VRINDAVAN",
        "vocal_style": "soft_male", "composition_type": "traditional_aarti",
        "music_model": "music_v2_5", "title": "ॐ जय जगदीश हरे | Kartik Purnima Vishnu Aarti | Shloka By Shloka",
        "display_title": "ॐ जय जगदीश हरे", "estimated_music_credits": 7198,
        "lyrics": lyrics, "source_lyrics": source_lyrics, "strict_lyric_plan": True,
        "allowed_repeat_lines": refrain,
        "text_origin": ("Public-domain Hindi Aarti traditionally attributed to Pt. Shardha Ram Phillauri "
                        "(1837–1881); fresh recording and arrangement; no third-party sound recording copied."),
        "scripture_sources": [
            "https://vedicdrishti.in/devotion/om-jai-jagdish-hare",
            "https://archive.org/details/arti-sangrah-khemraj-publishers",
            "https://the-epoch-institute.org/songs/om-jai-jagdish-hare",
        ],
        "text_review": "PENDING", "pronunciation_review": "PENDING",
        "requested_duration_seconds": 480, "sections": sections, "scenes": scenes,
        "music_direction": {
            "bpm": 82, "rhythm": "steady Keharwa 8-beat congregational Aarti cycle",
            "melodic_language": "Familiar North Indian Aarti contour in a fresh independent composition",
            "vocal_delivery": "Warm clear male lead, mixed response chorus, immediate hook, minimal melisma and exact Hindi words",
            "instruments": ["tanpura", "harmonium", "tabla", "bansuri", "soft manjira", "temple bells", "restrained strings"],
            "phrasing": "Each two-line verse resolves before the complete refrain; never omit or improvise words",
            "sync": "Vocal begins under one second; verse and refrain resolve on sam; instrumental answers only between complete lines",
            "avoid": "No long intro, missing lines, refrain-only looping, ad-libs, English lyrics, trailer drums or copied commercial melody",
        },
        "pronunciation_notes": {"जगदीश": "jag-deesh", "गहूँ": "ga-hoon", "अन्तर्यामी": "an-tar-yaa-mee",
                                "अगोचर": "a-go-char", "दीनबन्धु": "deen-ban-dhu", "सन्तन": "san-tan"},
        "shorts_policy": "vocals_first_v1", "shorts": [], "channel_id": CHANNEL,
        "public_publish_authorized": False, "upload_authorized": False, "schedule_enabled": False,
    }
    config = {
        "lao_folder_id": "446427d7-5722-4d59-a487-8de321325cbc",
        "artifact_roots": ["E:/ONE-Suite/lao-robot/worker"],
        "edit_tools": "C:/Users/pc/Documents/LAO/yatra-edit",
        "uploader_script": "C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py",
        "voice_overrides": {}, "credential_asset": None,
        "oauth_refresh_file": "C:/Users/pc/.one/credentials/youtube/shloka-by-shloka/oauth-refresh.json",
        "channel_id": CHANNEL,
        "autonomy_policy_path": "E:/ONE-Suite/one-company/floors/floor_12_youtube_studio/shloka_autonomy.json",
        "daily_schedule": {"enabled": False},
    }
    request = music_payload(mission)
    write(root / "mission.json", mission)
    write(root / "config.json", config)
    write(root / "channel-binding.json", {"brand": BRAND, "channel_id": CHANNEL, "mission_id": mission_id})
    write(root / "review-package/music-request.json", request)
    write(root / "review-package/metadata-brief.json", {
        "keyword": "Om Jai Jagdish Hare Aarti",
        "description": "Kartik Purnima and Dev Deepawali special Vishnu Aarti with clear Hindi lyrics and a fresh devotional arrangement.",
        "tags": ["om jai jagdish hare aarti", "ॐ जय जगदीश हरे", "vishnu aarti", "kartik purnima 2026",
                 "dev deepawali 2026", "jai shri hari", "hindi aarti"],
    })
    write(root / "review-package/thumbnail-brief.json", {
        "art": "images-quality-v2/quality-22.png", "title_lines": ["ॐ जय", "जगदीश हरे"],
        "subtitle": "कार्तिक पूर्णिमा विष्णु आरती", "hooks": ["संकट दूर करे", "जय श्री हरि"],
    })
    write(root / "review-package/commission.json", {
        "duration_seconds": 480, "variants": 1, "paid_attempts_authorized": 0,
        "credit_quote": None, "automatic_paid_retry": False, "lyrics_review": "PENDING",
        "pronunciation_review": "PENDING", "publish": False,
        "rights_basis": "Public-domain text; fresh recording and arrangement; source-edition review required",
    })
    write(root / "review-package/review-templates.json", {
        purpose: {"approved": False, "reviewer": None, "authorization_reference": None,
                  "binding_sha256": fingerprint(binding)}
        for purpose, binding in (("lyrics", lyrics_binding(mission)), ("music-spend-and-rights", request))
    })
    journal = Journal(root)
    journal.stage("TOPIC_SELECTION", {"mission_id": mission_id},
                  lambda: {"files": [str(root / "mission.json")], "deity": "Vishnu", "cost_usd": 0})
    for name in STAGES[1:]:
        journal.data["stages"].setdefault(name, {"status": "PENDING", "attempts": 0, "cost_usd": 0})
    journal.save()
    return {"status": "REVIEW_READY", "root": str(root), "mission": str(root / "mission.json"),
            "duration_seconds": 480, "estimated_music_credits": 7198, "paid_attempts_authorized": 0}


@enroll_on_create
def create_wednesday_ganesh_mission(root: Path, *, day: date) -> dict:
    """Prepare a strict original Wednesday Ganesh bhajan without provider side effects."""
    root = Path(root).resolve()
    if (root / "mission.json").exists():
        return {"status": "existing", "root": str(root), "mission": str(root / "mission.json")}
    section_names = [
        "Immediate Ganesh hook", "Wisdom and speech", "Courage after failure", "Humility",
        "Honest work", "Harmony at home", "Focused learning", "Courage in crisis",
        "Morning gratitude", "Final auspicious prayer",
    ]
    section_styles = [
        "Warm male lead begins on beat one; complete all four lines before any shehnai answer",
        "Clear syllabic delivery over harmonium and light dholak, no melismatic word loss",
        "A gentle melodic lift with restrained response chorus only after full written lines",
        "Strip back to voice and tanpura, then return to the groove after the fourth line",
        "Steady devotional pulse with soft manjira and no invented refrain",
        "Warm ensemble response after each complete couplet, lead remains forward",
        "Focused vocal delivery, sparse bansuri answers only between completed lines",
        "Confident rise without speeding up, substituting words or extending alaap",
        "Bright morning texture with harmonium and dholak under exact Hindi lyrics",
        "Strongest ensemble, complete the final word before a short bell resolution",
    ]
    sections = [
        {"name": name, "duration": 48,
         "lines": WEDNESDAY_GANESH_LYRICS[index * 4:(index + 1) * 4],
         "styles": [style, "92 BPM Keharwa 8-beat Ganesh bhajan", "precise Hindi diction"]}
        for index, (name, style) in enumerate(zip(section_names, section_styles))
    ]
    bible = (
        "Premium cinematic Hindu devotional artwork with one consistent canonical Lord Ganesha identity. "
        "Serene elephant face, compassionate eyes, one naturally curved trunk, two tusks with one traditionally "
        "broken, large ears, gold crown and red-gold garments. Exactly four anatomically coherent arms in every "
        "deity shot, with blessing hand, lotus, modak bowl or symbolic implement placed naturally; no extra hands, "
        "trunks, tusks, legs, feet, fingers or floating objects. Ganesha never worships himself or performs his own "
        "puja. The mouse companion may appear only as a small respectful secondary figure. No text, logo, watermark, "
        "collage, duplicate deity, malformed anatomy, cropped face or modern branding. Each scene must use a distinct "
        "location, camera distance, pose and lighting design. 16:9 landscape with safe 9:16 crop, sapphire, vermilion "
        "and antique-gold palette, cinematic depth and controlled volumetric light. "
    )
    scenes = [
        {"id": f"ganesh-{index:02d}", "image": f"images-quality-v2/quality-{index:02d}.png",
         "duration": 20, "reference_mode": "none" if index == 1 else "canonical",
         "prompt": bible + detail}
        for index, detail in enumerate(GANESH_SCENES, 1)
    ]
    mission_id = root.name
    mission = {
        "schema": "one.divya-mission/v2", "brand": BRAND, "agent_id": "naad",
        "head_agent": "helios", "floor_id": "12", "mission_id": mission_id,
        "production_date": day.isoformat(), "deity": "Ganesh", "preset": "GANESH_FESTIVAL",
        "vocal_style": "powerful_male", "composition_type": "original_bhajan",
        "music_model": "music_v2_5", "title": "प्रथम पुकार में गणपति | बुधवार गणेश भजन | Shloka By Shloka",
        "display_title": "प्रथम पुकार में गणपति", "estimated_music_credits": 7198,
        "lyrics": WEDNESDAY_GANESH_LYRICS, "strict_lyric_plan": True,
        "allowed_repeat_lines": [],
        "text_origin": "Original Hindi Ganesh devotional lyrics; not a scripture quotation",
        "scripture_sources": [], "text_review": "PENDING", "pronunciation_review": "PENDING",
        "requested_duration_seconds": 480, "sections": sections, "scenes": scenes,
        "music_direction": {
            "bpm": 92, "rhythm": "Keharwa, steady 8-beat devotional groove",
            "melodic_language": "Accessible festive Ganesh-bhajan melody with an immediate vocal hook and warm temple atmosphere",
            "vocal_delivery": "Warm powerful Indian male devotional lead from beat one, exact Hindi words, restrained response chorus",
            "instruments": ["tanpura", "harmonium", "dholak", "tabla", "manjira", "bansuri", "restrained shehnai", "temple bells"],
            "phrasing": "Sing each four-line block exactly once in written order; complete words before instrumental answers",
            "sync": "Resolve each couplet on sam; keep the lead vocal continuous enough for two complete vocal-first Shorts",
            "avoid": "No long intro, missing or substituted words, invented lyrics, repeated chorus loop, spoken narration, EDM or excessive alaap",
        },
        "shorts_policy": "vocals_first_retention_hooks_v2", "shorts": [], "channel_id": CHANNEL,
        "public_publish_authorized": False, "upload_authorized": False, "schedule_enabled": False,
    }
    config = {
        "lao_folder_id": "446427d7-5722-4d59-a487-8de321325cbc",
        "artifact_roots": ["E:/ONE-Suite/lao-robot/worker"],
        "edit_tools": "C:/Users/pc/Documents/LAO/yatra-edit",
        "uploader_script": "C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py",
        "voice_overrides": {}, "credential_asset": None,
        "oauth_refresh_file": "C:/Users/pc/.one/credentials/youtube/shloka-by-shloka/oauth-refresh.json",
        "channel_id": CHANNEL, "reuse_logged_in_image_session": True,
        "autonomy_policy_path": "E:/ONE-Suite/one-company/floors/floor_12_youtube_studio/shloka_autonomy.json",
        "daily_schedule": {"enabled": False},
    }
    request = music_payload(mission)
    write(root / "mission.json", mission)
    write(root / "config.json", config)
    write(root / "channel-binding.json", {"brand": BRAND, "channel_id": CHANNEL, "mission_id": mission_id})
    write(root / "review-package/music-request.json", request)
    write(root / "review-package/metadata-brief.json", {
        "keyword": "Ganesh Bhajan 2026", "primary_keyword": "Ganesh Bhajan 2026",
        "secondary_keywords": ["Wednesday Ganesh Bhajan", "Ganpati Bhajan", "बुधवार गणेश भजन"],
        "description": "Original Hindi Wednesday Ganesh bhajan for wisdom, courage, focus and an auspicious beginning.",
        "tags": ["ganesh bhajan 2026", "बुधवार गणेश भजन", "ganpati bhajan", "ganesh ji ke bhajan", "hindi devotional song", "ganesh song"],
    })
    write(root / "review-package/thumbnail-brief.json", {
        "art": "images-quality-v2/quality-18.png", "title_lines": ["प्रथम पुकार", "गणपति"],
        "subtitle": "8 मिनट का बुधवार गणेश भजन", "hooks": ["विघ्न कैसे दूर हों?", "बुद्धि कैसे जागे?"],
        "style": "SHLOKA_GOLDEN_BLUE_V1",
        "composition": "Ganesha on the left; clean sapphire-and-gold text-safe area on the right",
        "ctr_rules": ["large correct Hindi title", "no text over deity face or body", "mobile readability at 320x180", "single dominant subject", "no fake views or claims"],
    })
    write(root / "review-package/commission.json", {
        "duration_seconds": 480, "variants": 1, "paid_attempts_authorized": 0,
        "credit_quote": 7198, "automatic_paid_retry": False,
        "lyrics_review": "PENDING", "pronunciation_review": "PENDING", "publish": False,
    })
    write(root / "review-package/review-templates.json", {
        purpose: {"approved": False, "reviewer": None, "authorization_reference": None,
                  "binding_sha256": fingerprint(binding)}
        for purpose, binding in (("lyrics", lyrics_binding(mission)), ("music-spend-and-rights", request))
    })
    journal = Journal(root)
    journal.stage("TOPIC_SELECTION", {"mission_id": mission_id},
                  lambda: {"files": [str(root / "mission.json")], "deity": "Ganesh", "cost_usd": 0})
    for name in STAGES[1:]:
        journal.data["stages"].setdefault(name, {"status": "PENDING", "attempts": 0, "cost_usd": 0})
    journal.save()
    return {"status": "REVIEW_READY", "root": str(root), "mission": str(root / "mission.json"),
            "duration_seconds": 480, "estimated_music_credits": 7198, "paid_attempts_authorized": 0}


@enroll_on_create
def create_saturday_hanuman_mission(root: Path, *, day: date) -> dict:
    """Prepare a strict original Saturday Hanuman bhajan without provider side effects."""
    root = Path(root).resolve()
    if (root / "mission.json").exists():
        return {"status": "existing", "root": str(root), "mission": str(root / "mission.json")}
    lyrics = [
        "राम नाम की शक्ति जगा दो, वीर हनुमान हमारे।",
        "डगमग मन को राह दिखा दो, संकट मोचन प्यारे।",
        "अंजनीसुत, पवन के नंदन, साहस हृदय में भर दो।",
        "सेवा, सत्य और नम्रता से, जीवन पावन कर दो।",
        "जब-जब मन में भय घिर आए, राम-स्मरण सिखलाना।",
        "टूटी आशा फिर जुड़ जाए, ऐसा बल दे जाना।",
        "कठिन डगर पर धीरज रखना, तुमने जग को सिखाया।",
        "भक्ति बनी जब कर्म की शक्ति, हर संकट मिट पाया।",
        "सागर लाँघा राम-काज में, दृढ़ संकल्प तुम्हारा।",
        "छोटा समझे खुद को जो भी, उसको दो विश्वास तुम्हारा।",
        "ज्ञान, विनय और शौर्य तुम्हारा, तीनों दीप जलाएँ।",
        "अहंकार के घोर अँधेरे, सेवा से मिट जाएँ।",
        "लक्ष्मण के हित पर्वत लाए, करुणा धर्म निभाया।",
        "अपने बल का मान न करके, राम-नाम ही गाया।",
        "ऐसी निष्ठा हम भी पाएँ, वचन सदा निभाएँ।",
        "दीन-दुखी की सेवा करके, जीवन सफल बनाएँ।",
        "बजरंगी, बल के दाता, क्रोध विवेक में ढालो।",
        "कटु वाणी को मधुर बनाकर, रिश्तों में सुख डालो।",
        "मेहनत से जो पथ बनता है, उस पर कदम बढ़ाएँ।",
        "हार मिले तो सीख सँजोकर, फिर साहस दिखलाएँ।",
        "सिंदूरी प्रभा तुम्हारी, भोर नया जगाती।",
        "मन-मंदिर में राम की छवि, हर संशय मिटाती।",
        "श्वास-श्वास में नाम बसे तो, चंचलता थम जाए।",
        "भक्ति और पुरुषार्थ मिलें तो, भाग्य स्वयं मुस्काए।",
        "विद्या पाने वाले मन को, एकाग्रता दे देना।",
        "श्रम करने वाले हाथों को, सच्ची दिशा दे देना।",
        "बल का उपयोग रक्षा में हो, छल से दूर रहें हम।",
        "राम-काज की भावना लेकर, जन-हित में बढ़ें हम।",
        "शनिवार की पावन बेला, दीप तुम्हारे द्वारे।",
        "मन का बोझ उतार रहे हैं, सुन लो भाव हमारे।",
        "रोग, शोक और चिंता में भी, आशा कभी न टूटे।",
        "नाम तुम्हारा लेते-लेते, साहस फिर से फूटे।",
        "केसरिया ध्वजा लहराए, राम-धुन मन में गूँजे।",
        "भक्ति का यह सरल उजाला, घर-आँगन में पूजे।",
        "जाति-पाँति के भेद मिटाकर, प्रेम सभी अपनाएँ।",
        "मानवता की सच्ची सेवा, पूजा बनती जाए।",
        "रामदूत, तुम राह दिखाओ, सत्य पथ न बिसराएँ।",
        "संकट में भी धर्म सँभालें, निर्बल को अपनाएँ।",
        "राम नाम की शक्ति जगा दो, वीर हनुमान हमारे।",
        "डगमग मन को राह दिखा दो, संकट मोचन प्यारे।",
    ]
    section_names = [
        "Immediate Hanuman hook", "Courage in fear", "Resolve and humility", "Compassionate service",
        "Strength with wisdom", "Inner Ram devotion", "Focused effort", "Saturday prayer",
        "Community and duty", "Final Sankat Mochan blessing",
    ]
    section_styles = [
        "Powerful warm male lead begins on beat one; sing all four lines before any instrumental answer",
        "Lead remains forward over steady dholak; no missing consonants or stretched filler syllables",
        "Confident melodic lift with restrained male response chorus only after complete written lines",
        "Voice, harmonium and tanpura lead; bells appear only between completed couplets",
        "Energetic but devotional delivery; keep exact word order and avoid shouted distortion",
        "Softer intimate verse, then restore the full Keharwa groove without adding lyrics",
        "Clear syllabic phrasing with bansuri answers only after the fourth line",
        "Temple atmosphere and warm chorus; no long instrumental break or repeated hook loop",
        "Strong ensemble supports the lead while every Hindi word remains intelligible",
        "Repeat only the two written closing hook lines, complete the last word, then a short bell resolution",
    ]
    sections = [
        {"name": name, "duration": 48, "lines": lyrics[index * 4:(index + 1) * 4],
         "styles": [style, "94 BPM Keharwa 8-beat Hanuman bhajan", "precise Hindi diction"]}
        for index, (name, style) in enumerate(zip(section_names, section_styles))
    ]
    scene_details = [
        "Lord Hanuman standing at a sunrise temple gateway, right hand blessing and saffron flag behind him.",
        "Close compassionate Hanuman portrait, clear expressive eyes, gold crown and soft diya bokeh.",
        "Hanuman kneeling respectfully before distant Lord Rama and Sita in a luminous forest shrine.",
        "Wide mountain ridge at dawn, Hanuman holding the Sanjeevani mountain in one connected raised hand.",
        "Quiet temple courtyard with Hanuman seated in Ram meditation, saffron and sapphire morning light.",
        "Dynamic but reverent leap above the ocean, one coherent body and one natural tail, no battle violence.",
        "Hanuman carrying Rama's ring in a forest clearing, calm alert posture and warm god rays.",
        "Close view of Hanuman's blessing hand and gada while the full face remains visible.",
        "Hanuman beside a riverside Ram shrine at blue hour, lamps reflected on still water.",
        "Devotees seen as distant respectful silhouettes beneath a grand Hanuman temple arch.",
        "Hanuman reading the Ramayana in a lamp-lit stone chamber, book text not visible.",
        "Temple bells and saffron flags in foreground with Hanuman framed at the far carved doorway.",
        "Hanuman protecting a small village from a distant storm, peaceful guardian stance, no combat.",
        "Close profile portrait with saffron rim light and clean dark-blue caption space.",
        "Devotional still life of sindoor, marigold, diya and gada before a distant Hanuman shrine.",
        "Golden forest pavilion with Hanuman, soft petals and restrained volumetric sunlight.",
        "Hanuman and a small group of vanaras building the Ram Setu from a respectful wide distance.",
        "Moonlit temple steps with Hanuman seated in prayer to Lord Rama, no self-worship.",
        "Festival evening courtyard, suspended lamps and Hanuman as the single dominant subject.",
        "Rain-washed temple exterior reflecting saffron lamps, Hanuman beneath a carved canopy.",
        "Hanuman opening his heart symbolically to reveal a tiny radiant Rama-Sita image, tasteful and non-graphic.",
        "Wide sunrise tableau with a saffron flag leading toward a luminous Hanuman shrine.",
        "Final uplifting Hanuman portrait with expanding antique-gold light and marigold petals.",
        "Closing prayer image of Hanuman beside one steady diya against a calm midnight-blue background.",
    ]
    bible = (
        "Premium cinematic Hindu devotional artwork with one consistent canonical Lord Hanuman identity. "
        "Compassionate vanara face, clear expressive eyes, traditional gold crown, saffron-red dhoti, sacred thread, "
        "athletic but devotional proportions and one natural connected tail. Exactly two arms and two legs unless a "
        "specific traditional symbolic scene requires otherwise; no extra hands, feet, toes, tails, faces or detached "
        "objects. Gada must be intact and held naturally. Hanuman worships Lord Rama and never worships himself or "
        "performs his own puja. No text, logo, watermark, collage, duplicate deity, modern superhero costume, violent "
        "gore or malformed anatomy. Each scene must use a distinct location, camera distance, pose and lighting design. "
        "16:9 landscape with safe 9:16 crop, sapphire blue, saffron and antique-gold palette, cinematic depth and "
        "controlled volumetric light. "
    )
    scenes = [
        {"id": f"hanuman-{index:02d}", "image": f"images-quality-v2/quality-{index:02d}.png",
         "duration": 20, "reference_mode": "none" if index == 1 else "canonical",
         "prompt": bible + detail}
        for index, detail in enumerate(scene_details, 1)
    ]
    mission_id = root.name
    mission = {
        "schema": "one.divya-mission/v2", "brand": BRAND, "agent_id": "naad",
        "head_agent": "helios", "floor_id": "12", "mission_id": mission_id,
        "production_date": day.isoformat(), "deity": "Hanuman", "preset": "HANUMAN_DIVINE_POWER",
        "vocal_style": "powerful_male", "composition_type": "original_bhajan",
        "music_model": "music_v2_5", "title": "राम नाम की शक्ति जगा दो | शनिवार हनुमान भजन | Shloka By Shloka",
        "display_title": "राम नाम की शक्ति जगा दो", "estimated_music_credits": 7198,
        "lyrics": lyrics, "strict_lyric_plan": True,
        "allowed_repeat_lines": [lyrics[0], lyrics[1]],
        "text_origin": "Original Hindi Hanuman devotional lyrics for Saturday; not a scripture quotation",
        "scripture_sources": [], "text_review": "PENDING", "pronunciation_review": "PENDING",
        "requested_duration_seconds": 480, "sections": sections, "scenes": scenes,
        "music_direction": {
            "bpm": 94, "rhythm": "Keharwa, steady 8-beat energetic devotional groove",
            "melodic_language": "Immediate memorable North Indian Hanuman-bhajan hook with a heroic but reverent contour",
            "vocal_delivery": "Powerful warm Indian male devotional lead from beat one, exact Hindi words, restrained male response chorus",
            "instruments": ["tanpura", "harmonium", "dholak", "tabla", "manjira", "bansuri", "restrained temple bells", "low strings"],
            "phrasing": "Sing every four-line block exactly once in written order; only the two final written hook lines may repeat",
            "sync": "Resolve couplets on sam; continuous vocals support two complete vocal-first Shorts with no mid-word cuts",
            "avoid": "No instrumental intro, missing or substituted words, invented lyrics, refrain-only loop, spoken narration, EDM, trailer drums or excessive alaap",
        },
        "pronunciation_notes": {"अंजनीसुत": "an-ja-nee-sut", "पवन": "pa-van", "संकट मोचन": "san-kat mo-chan", "बजरंगी": "ba-jran-gee"},
        "shorts_policy": "vocals_first_retention_hooks_v2", "shorts": [], "channel_id": CHANNEL,
        "public_publish_authorized": False, "upload_authorized": False, "schedule_enabled": False,
    }
    config = {
        "lao_folder_id": "446427d7-5722-4d59-a487-8de321325cbc",
        "artifact_roots": ["E:/ONE-Suite/lao-robot/worker"],
        "edit_tools": "C:/Users/pc/Documents/LAO/yatra-edit",
        "uploader_script": "C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py",
        "voice_overrides": {}, "credential_asset": None,
        "oauth_refresh_file": "C:/Users/pc/.one/credentials/youtube/shloka-by-shloka/oauth-refresh.json",
        "channel_id": CHANNEL, "reuse_logged_in_image_session": True,
        "autonomy_policy_path": "E:/ONE-Suite/one-company/floors/floor_12_youtube_studio/shloka_autonomy.json",
        "daily_schedule": {"enabled": False},
    }
    request = music_payload(mission)
    write(root / "mission.json", mission)
    write(root / "config.json", config)
    write(root / "channel-binding.json", {"brand": BRAND, "channel_id": CHANNEL, "mission_id": mission_id})
    write(root / "review-package/music-request.json", request)
    write(root / "review-package/metadata-brief.json", {
        "keyword": "Hanuman Bhajan 2026", "primary_keyword": "Hanuman Bhajan 2026",
        "secondary_keywords": ["Saturday Hanuman Bhajan", "Sankat Mochan Hanuman", "शनिवार हनुमान भजन"],
        "description": "Original Hindi Saturday Hanuman bhajan for courage, Ram devotion, service and inner strength.",
        "tags": ["hanuman bhajan 2026", "शनिवार हनुमान भजन", "sankat mochan hanuman", "bajrangbali bhajan", "ram bhajan", "hindi devotional song"],
    })
    write(root / "review-package/thumbnail-brief.json", {
        "art": "images-quality-v2/quality-14.png", "title_lines": ["राम नाम की", "शक्ति"],
        "subtitle": "8 मिनट का शनिवार हनुमान भजन", "hooks": ["डर कैसे मिटे?", "साहस कैसे जागे?"],
        "style": "SHLOKA_GOLDEN_BLUE_V1",
        "composition": "Hanuman on the left; clean sapphire-and-gold text-safe area on the right",
        "ctr_rules": ["large correct Hindi title", "no text over deity face or body", "mobile readability at 320x180", "single dominant subject", "no fake views or claims"],
    })
    write(root / "review-package/commission.json", {
        "duration_seconds": 480, "variants": 1, "paid_attempts_authorized": 0,
        "credit_quote": 7198, "automatic_paid_retry": False,
        "lyrics_review": "PENDING", "pronunciation_review": "PENDING", "publish": False,
    })
    write(root / "review-package/review-templates.json", {
        purpose: {"approved": False, "reviewer": None, "authorization_reference": None,
                  "binding_sha256": fingerprint(binding)}
        for purpose, binding in (("lyrics", lyrics_binding(mission)), ("music-spend-and-rights", request))
    })
    journal = Journal(root)
    journal.stage("TOPIC_SELECTION", {"mission_id": mission_id},
                  lambda: {"files": [str(root / "mission.json")], "deity": "Hanuman", "cost_usd": 0})
    for name in STAGES[1:]:
        journal.data["stages"].setdefault(name, {"status": "PENDING", "attempts": 0, "cost_usd": 0})
    journal.save()
    return {"status": "REVIEW_READY", "root": str(root), "mission": str(root / "mission.json"),
            "duration_seconds": 480, "estimated_music_credits": 7198, "paid_attempts_authorized": 0}


@enroll_on_create
def create_thursday_vishnu_mission(root: Path, *, day: date) -> dict:
    """Prepare a generic Thursday Shri Hari bhajan with one continuous music identity."""
    root = Path(root).resolve()
    if (root / "mission.json").exists():
        return {"status": "existing", "root": str(root), "mission": str(root / "mission.json")}
    hook = THURSDAY_VISHNU_HOOK
    lyric_sections = [
        {"label": "मुखड़ा", "lines": hook},
        {"label": "अंतरा 1", "rhyme_scheme": "AABB", "lines": THURSDAY_VISHNU_ANTARA_1,
         "rhyme_review": [
             {"lines": [1, 2], "ending_phrases": ["धीर बँधाया", "सवेरा आया"], "audible_rhyme": True},
             {"lines": [3, 4], "ending_phrases": ["न चाहूँ", "मैं आऊँ"], "audible_rhyme": True},
         ]},
        {"label": "मुखड़ा", "lines": hook},
        {"label": "अंतरा 2", "rhyme_scheme": "AABB", "lines": THURSDAY_VISHNU_ANTARA_2,
         "rhyme_review": [
             {"lines": [1, 2], "ending_phrases": ["सँवर जाओ", "कर्म निभाओ"], "audible_rhyme": True},
             {"lines": [3, 4], "ending_phrases": ["से लड़ना", "होकर बढ़ना"], "audible_rhyme": True},
         ]},
        {"label": "मुखड़ा", "lines": hook},
        {"label": "समापन", "lines": THURSDAY_VISHNU_ENDING},
    ]
    lyrics = [line for section in lyric_sections for line in section["lines"]]
    section_styles = [
        "Male lead begins on beat one with the complete hook; no instrumental intro",
        "Warm clear solo over harmonium and steady dholak; finish every word",
        "Same melody and singer; gentle response chorus only after complete written lines",
        "Continue without reset, key change or new-song opening; restrained bansuri answers",
        "Same hook and melodic identity with a modest emotional lift, not a restart",
        "Complete both final lines, then allow only a short instrumental resolution",
    ]
    sections = [
        {"name": row["label"], "duration": 80 if row["label"] != "समापन" else 72,
         "lines": row["lines"],
         "styles": [style, "92 BPM Keharwa 8-beat Vishnu bhajan", "precise Hindi diction"]}
        for row, style in zip(lyric_sections, section_styles)
    ]
    bible = (
        "Premium cinematic Hindu devotional artwork with one consistent canonical Lord Vishnu identity. "
        "Exactly four anatomically coherent arms whenever the full deity is visible; shankha, chakra, gada and "
        "lotus only, each held naturally. Serene blue complexion, compassionate eyes, ornate crown, yellow-gold "
        "pitambar and Vaishnava tilak. Vishnu never worships himself or performs his own puja. No trident, flute, "
        "duplicate deity, extra limbs, malformed hands, text, logo, watermark or collage. Every scene uses a "
        "distinct location, camera distance, pose and lighting design. Sapphire, midnight blue and antique-gold "
        "palette, strong cinematic depth, controlled god rays, 16:9 landscape with safe 9:16 crop. "
    )
    scenes = [
        {"id": f"vishnu-{index:02d}", "image": f"images-quality-v2/quality-{index:02d}.png",
         "duration": 20, "reference_mode": "none" if index == 1 else "canonical",
         "prompt": bible + detail}
        for index, detail in enumerate(THURSDAY_VISHNU_SCENES, 1)
    ]
    mission_id = root.name
    songwriting = commission_fields(
        addressee="भगवान श्रीहरि विष्णु",
        central_emotion="चिंता से विश्वास और सेवा की ओर बढ़ती शांत प्रार्थना",
        main_idea="नारायण नाम मन को दिशा, साहस और निर्मल कर्म देता है",
        emotional_arc=["भटकाव में पुकार", "विश्वास और धर्म के प्रतीकों से सीख", "समर्पण और शांति"],
        hook_lines=hook,
    )
    mission = {
        "schema": "one.divya-mission/v2", "brand": BRAND, "agent_id": "naad",
        "head_agent": "helios", "floor_id": "12", "mission_id": mission_id,
        "production_date": day.isoformat(), "deity": "Vishnu", "preset": "KRISHNA_VRINDAVAN",
        "vocal_style": "soft_male", "composition_type": "original_bhajan",
        "music_model": "music_v2_5",
        "title": "श्रीहरि, मन में अपना धाम बनाओ | गुरुवार विष्णु भजन 2026 | Shloka By Shloka",
        "display_title": "श्रीहरि, मन में अपना धाम बनाओ", "estimated_music_credits": 7198,
        "lyrics": lyrics, "lyric_sections": lyric_sections, "songwriting": songwriting,
        "songwriting_review": {key: True for key in (
            "natural_hindi", "connected_meaning", "audible_rhyme", "cadence_and_breathing",
            "memorable_chorus", "devotional_accuracy", "no_forced_fillers", "no_reference_imitation")},
        "strict_lyric_plan": True, "allowed_repeat_lines": hook,
        "text_origin": "Original Hindi Thursday Vishnu devotional lyrics; not a scripture quotation",
        "scripture_sources": [], "text_review": "PENDING", "pronunciation_review": "PENDING",
        "requested_duration_seconds": 480, "sections": sections, "scenes": scenes,
        "music_direction": {
            "bpm": 92, "rhythm": "Keharwa, steady 8-beat devotional groove without sectional resets",
            "melodic_language": "One memorable North Indian Vishnu-bhajan melody with a calm emotional rise",
            "vocal_delivery": "One warm Indian male devotional lead from beat one, exact Hindi words throughout",
            "instruments": ["tanpura", "harmonium", "dholak", "tabla", "manjira", "bansuri", "temple bells"],
            "phrasing": "Sing every written line completely in order; instrumental answers only after line endings",
            "sync": "Keep one singer, key, tempo, taal, melody and mix across the entire continuous song",
            "avoid": "No missing or substituted words, no invented lyrics, no long intro, no section restart, no key change, no stitched-song feeling, no excessive alaap",
        },
        "shorts_policy": "vocals_first_retention_hooks_v2", "shorts": [], "channel_id": CHANNEL,
        "public_publish_authorized": False, "upload_authorized": False, "schedule_enabled": False,
    }
    config = {
        "lao_folder_id": "446427d7-5722-4d59-a487-8de321325cbc",
        "artifact_roots": ["E:/ONE-Suite/lao-robot/worker"],
        "edit_tools": "C:/Users/pc/Documents/LAO/yatra-edit",
        "uploader_script": "C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py",
        "voice_overrides": {}, "credential_asset": None,
        "oauth_refresh_file": "C:/Users/pc/.one/credentials/youtube/shloka-by-shloka/oauth-refresh.json",
        "channel_id": CHANNEL, "reuse_logged_in_image_session": True,
        "autonomy_policy_path": "E:/ONE-Suite/one-company/floors/floor_12_youtube_studio/shloka_autonomy.json",
        "daily_schedule": {"enabled": False},
    }
    request = music_payload(mission)
    write(root / "mission.json", mission)
    write(root / "config.json", config)
    write(root / "channel-binding.json", {"brand": BRAND, "channel_id": CHANNEL, "mission_id": mission_id})
    write(root / "review-package/music-request.json", request)
    write(root / "review-package/metadata-brief.json", {
        "keyword": "Vishnu Bhajan 2026", "primary_keyword": "Thursday Vishnu Bhajan",
        "secondary_keywords": ["Shri Hari Bhajan", "Narayan Bhajan", "गुरुवार विष्णु भजन"],
        "description": "Original Hindi Thursday Vishnu bhajan for faith, calm, service and right action.",
        "tags": ["vishnu bhajan 2026", "गुरुवार विष्णु भजन", "shri hari bhajan", "narayan bhajan", "hindi devotional song", "vishnu song"],
    })
    write(root / "review-package/thumbnail-brief.json", {
        "art": "images-quality-v2/quality-12.png", "title_lines": ["चिंता मिटेगी?", "श्रीहरि सुनेंगे"],
        "subtitle": "8 मिनट का गुरुवार विष्णु भजन", "hooks": ["मन को दिशा कैसे मिले?", "चिंता कब शांत होगी?"],
        "style": "SHLOKA_GOLDEN_BLUE_V1",
        "composition": "Vishnu on the left; clean sapphire-and-gold story space on the right",
        "ctr_rules": ["short bold story hook", "no text over deity face or body", "mobile readability at 160x90", "single dominant subject", "no fake claims"],
    })
    write(root / "review-package/commission.json", {
        "duration_seconds": 480, "variants": 1, "paid_attempts_authorized": 0,
        "credit_quote": 7198, "automatic_paid_retry": False,
        "lyrics_review": "PENDING", "pronunciation_review": "PENDING", "publish": False,
    })
    write(root / "review-package/review-templates.json", {
        purpose: {"approved": False, "reviewer": None, "authorization_reference": None,
                  "binding_sha256": fingerprint(binding)}
        for purpose, binding in (("lyrics", lyrics_binding(mission)), ("music-spend-and-rights", request))
    })
    journal = Journal(root)
    journal.stage("TOPIC_SELECTION", {"mission_id": mission_id},
                  lambda: {"files": [str(root / "mission.json")], "deity": "Vishnu", "cost_usd": 0})
    for name in STAGES[1:]:
        journal.data["stages"].setdefault(name, {"status": "PENDING", "attempts": 0, "cost_usd": 0})
    journal.save()
    return {"status": "REVIEW_READY", "root": str(root), "mission": str(root / "mission.json"),
            "duration_seconds": 480, "estimated_music_credits": 7198, "paid_attempts_authorized": 0}


@enroll_on_create
def create_daily_mission(root: Path, *, day: date, deity: str = "Lakshmi") -> dict:
    """Create today's review package without provider or publishing side effects."""
    root = Path(root).resolve()
    if (root / "mission.json").exists():
        return {"status": "existing", "root": str(root), "mission": str(root / "mission.json")}
    if deity.casefold() in {"tulsi", "tulsi-vishnu", "tulsi_vivah", "tulsi vivah"}:
        return create_tulsi_vivah_mission(root, day=day)
    if deity.casefold() in {"shiva", "ravi pradosh", "pradosh", "kashi vishwanath"}:
        return create_ravi_pradosh_shiva_mission(root, day=day)
    if deity.casefold() in {"thursday vishnu", "brihaspativar vishnu", "generic vishnu"}:
        return create_thursday_vishnu_mission(root, day=day)
    if deity.casefold() in {"vishnu", "kartik purnima", "dev deepawali", "om jai jagdish hare"}:
        return create_kartik_purnima_vishnu_mission(root, day=day)
    if deity.casefold() in {"ganesh", "ganesha", "ganpati", "wednesday ganesh"}:
        return create_wednesday_ganesh_mission(root, day=day)
    if deity.casefold() in {"hanuman", "bajrangbali", "sankat mochan", "saturday hanuman"}:
        return create_saturday_hanuman_mission(root, day=day)
    if deity.casefold() != "lakshmi":
        raise ValueError("This reviewed daily template currently supports Lakshmi, Ganesh, Hanuman and approved festival presets")

    title = "माँ लक्ष्मी आओ, दीप जलाओ | Lakshmi Bhajan | Shloka By Shloka"
    hook = FRIDAY_LAKSHMI_LYRICS[:4]
    verse1 = FRIDAY_LAKSHMI_LYRICS[4:8]
    verse2 = FRIDAY_LAKSHMI_LYRICS[8:12]
    verse3 = FRIDAY_LAKSHMI_LYRICS[12:16]
    verse4 = FRIDAY_LAKSHMI_LYRICS[16:20]
    bridge = FRIDAY_LAKSHMI_LYRICS[20:24]
    section_rows = [
        ("Immediate sung hook", hook, "Lead vocal begins in the first second; tanpura and soft harmonium"),
        ("Verse 1 honest prosperity", verse1, "Warm female solo; clear syllables, light tabla after line one"),
        ("Refrain intimate", hook, "Soft response chorus; no instrumental phrase over sung words"),
        ("Verse 2 service", verse2, "Veena answers only after complete lines; restrained manjira"),
        ("Verse 3 inner light", verse3, "Harmonium and tanpura, gently rising melodic contour"),
        ("Refrain lifted", hook, "Fuller chorus while the lead remains forward and intelligible"),
        ("Verse 4 gratitude", verse4, "Warm strings and bansuri between phrases, steady Keharwa"),
        ("Bridge humility", bridge, "Strip back to voice and tanpura, then tabla returns"),
        ("Final chorus", hook + verse1, "Strongest ensemble; exact lyrics, no improvised words"),
        ("Closing prayer", verse4 + hook, "Complete final word before reverb tail; no instrumental-only ending"),
    ]
    sections = [
        {"name": name, "duration": 48, "lines": lines * 2,
         "styles": [style, "76 BPM Keharwa 8-beat rhythm", "precise Hindi diction"]}
        for name, lines, style in section_rows
    ]
    bible = (
        "Original cinematic devotional artwork, respectful Hindu iconography, consistent canonical Lakshmi identity. "
        "Warm compassionate face, gold crown, red-gold sari, lotus motifs, two anatomically correct arms unless the "
        "scene explicitly needs a traditional four-arm depiction; never mix arm counts within a shot. Lakshmi never "
        "worships herself and never performs her own puja. No other deity impersonation. No text, logo, watermark, "
        "collage, malformed hands, extra fingers or cropped sacred objects. 16:9 landscape with safe central framing "
        "for a 9:16 crop; high-detail sapphire, crimson and antique-gold cinematic lighting. "
    )
    scenes = [
        {"id": f"lakshmi-{i:02d}", "image": f"images-quality-v2/quality-{i:02d}.png",
         "duration": 20, "reference_mode": "none" if i == 1 else "canonical",
         "prompt": bible + detail}
        for i, detail in enumerate(LAKSHMI_SCENES, 1)
    ]
    mission_id = root.name
    mission = {
        "schema": "one.divya-mission/v2", "brand": BRAND, "agent_id": "naad",
        "head_agent": "helios", "floor_id": "12", "mission_id": mission_id,
        "production_date": day.isoformat(), "deity": "Lakshmi", "preset": "LAKSHMI_GOLDEN",
        "vocal_style": "female_devotional", "composition_type": "original_bhajan",
        "music_model": "music_v2_5", "title": title, "display_title": "माँ लक्ष्मी आओ",
        "estimated_music_credits": 7198,
        "lyrics": FRIDAY_LAKSHMI_LYRICS,
        "text_origin": "Original Hindi devotional lyrics; not a scripture quotation",
        "scripture_sources": [], "text_review": "PENDING", "pronunciation_review": "PENDING",
        "requested_duration_seconds": 480, "sections": sections, "scenes": scenes,
        "music_direction": {
            "bpm": 76, "rhythm": "Keharwa, steady 8-beat cycle",
            "melodic_language": "Yaman-inspired devotional contour; accessible, not presented as a strict classical rendition",
            "vocal_delivery": "Warm female devotional lead, immediate vocal hook, minimal melisma, exact Hindi words",
            "instruments": ["tanpura", "harmonium", "tabla", "veena", "sparse bansuri", "soft manjira", "restrained temple bells"],
            "phrasing": "Four-line phrases, syllabic delivery and complete words before any instrumental answer",
            "sync": "Four-line phrases resolve on the sam; instrumental answers only between completed lyric lines",
            "avoid": "No long intro, no missing words, no ad-libs, no English lyrics, no cinematic trailer drums",
        },
        "shorts_policy": "vocals_first_v1", "shorts": [], "channel_id": CHANNEL,
        "public_publish_authorized": False, "upload_authorized": False, "schedule_enabled": False,
    }
    config = {
        "lao_folder_id": "446427d7-5722-4d59-a487-8de321325cbc",
        "artifact_roots": ["E:/ONE-Suite/lao-robot/worker"],
        "edit_tools": "C:/Users/pc/Documents/LAO/yatra-edit",
        "uploader_script": "C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py",
        "voice_overrides": {}, "credential_asset": None,
        "oauth_refresh_file": "C:/Users/pc/.one/credentials/youtube/shloka-by-shloka/oauth-refresh.json", "channel_id": CHANNEL,
        "autonomy_policy_path": "E:/ONE-Suite/one-company/floors/floor_12_youtube_studio/shloka_autonomy.json",
        "daily_schedule": {"enabled": False},
    }
    request = music_payload(mission)
    write(root / "mission.json", mission)
    write(root / "config.json", config)
    write(root / "channel-binding.json", {"brand": BRAND, "channel_id": CHANNEL, "mission_id": mission_id})
    write(root / "review-package/music-request.json", request)
    write(root / "review-package/metadata-brief.json", {
        "keyword": "Lakshmi Bhajan", "description": "Original Hindi Lakshmi Bhajan for Friday prayer, gratitude and inner prosperity.",
        "tags": ["lakshmi bhajan", "माँ लक्ष्मी भजन", "friday bhajan", "lakshmi mata song", "hindi devotional song"],
    })
    write(root / "review-package/commission.json", {
        "duration_seconds": 480, "variants": 1, "paid_attempts_authorized": 0,
        "credit_quote": None, "automatic_paid_retry": False,
        "lyrics_review": "PENDING", "pronunciation_review": "PENDING", "publish": False,
    })
    write(root / "review-package/review-templates.json", {
        purpose: {"approved": False, "reviewer": None, "authorization_reference": None,
                  "binding_sha256": fingerprint(binding)}
        for purpose, binding in (("lyrics", lyrics_binding(mission)), ("music-spend-and-rights", request))
    })
    journal = Journal(root)
    journal.stage("TOPIC_SELECTION", {"mission_id": mission_id},
                  lambda: {"files": [str(root / "mission.json")], "deity": "Lakshmi", "cost_usd": 0})
    for name in STAGES[1:]:
        journal.data["stages"].setdefault(name, {"status": "PENDING", "attempts": 0, "cost_usd": 0})
    journal.save()
    return {"status": "REVIEW_READY", "root": str(root), "mission": str(root / "mission.json"),
            "duration_seconds": 480, "paid_attempts_authorized": 0}


def switch_to_lakshmi_aarti(root: Path) -> dict:
    """Preserve the original draft and commission a verified traditional Aarti."""
    root = Path(root).resolve()
    mission = read(root / "mission.json")
    if mission.get("deity") != "Lakshmi":
        raise ValueError("Lakshmi mission required")
    if mission.get("composition_type") == "traditional_aarti":
        return {"status": "existing", "root": str(root)}

    write(root / "review-package/original-bhajan-reserve.json", {
        "title": mission["title"], "lyrics": mission["lyrics"],
        "music_direction": mission.get("music_direction"),
        "status": "PRESERVED_FOR_FUTURE_RELEASE",
    })
    refrain = LAKSHMI_AARTI[:2]
    verses = [LAKSHMI_AARTI[index:index + 2] for index in range(2, len(LAKSHMI_AARTI), 2)]
    rows = [("Opening Aarti refrain", refrain,
             "Lead begins within the first second; congregation answers the complete refrain")]
    rows.extend((f"Aarti verse {index}", verse + refrain,
                 "Warm female lead with a restrained response chorus; every printed word remains audible")
                for index, verse in enumerate(verses, 1))
    rows.extend([
        ("Devotional lift", verses[3] + refrain,
         "Full ensemble lift without tempo change or improvised lyric syllables"),
        ("Closing Aarti refrain", refrain * 2,
         "Complete final refrain before bells and reverb; no instrumental-only ending"),
    ])
    mission.update(
        title="ॐ जय लक्ष्मी माता | संपूर्ण लक्ष्मी आरती | Shloka By Shloka",
        display_title="ॐ जय लक्ष्मी माता", composition_type="traditional_aarti",
        lyrics=LAKSHMI_AARTI,
        text_origin=("Traditional Lakshmi Aarti; author unknown. Common Gita Press-aligned reading, "
                     "independently recorded with a fresh arrangement; no third-party recording copied."),
        scripture_sources=LAKSHMI_AARTI_SOURCES,
        text_review="PENDING", pronunciation_review="PENDING",
        sections=[{"name": name, "duration": 48, "lines": lines,
                   "styles": [style, "76 BPM Keharwa 8-beat Aarti rhythm", "precise Hindi diction"]}
                  for name, lines, style in rows],
        music_direction={
            "bpm": 76, "rhythm": "steady Keharwa 8-beat Aarti cycle",
            "melodic_language": "Traditional congregational Aarti contour in a fresh independent performance",
            "vocal_delivery": "Warm female lead, clear response chorus, minimal melisma and exact verified words",
            "instruments": ["tanpura", "harmonium", "tabla", "veena", "soft manjira", "restrained temple bells"],
            "phrasing": "Each two-line verse resolves before the full refrain; preserve every compound word",
            "sync": "Verse cadence and refrain resolve on sam; instrumental answers only between complete lines",
            "avoid": "No copied commercial recording, long intro, missing words, ad-libs or English lyrics",
        },
        pronunciation_notes={
            "निसिदिन": "ni-si-din", "हर-विष्णु-धाता": "har-vish-nu-dhaa-taa",
            "निरंजनि": "ni-ran-ja-ni", "भवनिधि": "bha-va-ni-dhi",
            "क्षीरोदधि-जाता": "kshee-ro-da-dhi jaa-taa", "उर": "ur",
        },
    )
    request = music_payload(mission)
    write(root / "mission.json", mission)
    write(root / "review-package/music-request.json", request)
    write(root / "review-package/metadata-brief.json", {
        "keyword": "Lakshmi Aarti",
        "description": "Om Jai Lakshmi Mata full Hindi Aarti with lyrics, fresh vocals and an original devotional arrangement.",
        "tags": ["om jai lakshmi mata", "lakshmi aarti", "लक्ष्मी माता की आरती", "friday aarti",
                 "mahalakshmi aarti", "hindi aarti", "laxmi ji ki aarti"],
    })
    write(root / "review-package/commission.json", {
        "duration_seconds": 480, "variants": 1, "paid_attempts_authorized": 0,
        "credit_quote": None, "automatic_paid_retry": False,
        "lyrics_review": "PENDING", "pronunciation_review": "PENDING", "publish": False,
        "rights_basis": "Traditional text; fresh recording and arrangement; source edition review required",
    })
    write(root / "review-package/review-templates.json", {
        purpose: {"approved": False, "reviewer": None, "authorization_reference": None,
                  "binding_sha256": fingerprint(binding)}
        for purpose, binding in (("lyrics", lyrics_binding(mission)), ("music-spend-and-rights", request))
    })
    return {"status": "REVIEW_READY", "root": str(root), "composition_type": "traditional_aarti",
            "verses": len(verses), "duration_seconds": 480, "paid_attempts_authorized": 0}

"""Calibration of original production component pixels (not evidence frames).
Fixed 1920x1080 capture and unchanged MayOS source. Schemes encode definite
foreground bits only, no artwork/screenshots or secrets. Actual acceptance
requires unedited live QMP input plus the separate serial/block/owner checks.
Any unrecognized label, backdrop or grammar fails closed; no fuzzy match.
"""
import hashlib
from PIL import ImageChops

def box(b):
    return tuple(round(v*1.5) for v in b)

def mask(im, bounds, style):
    part=im.crop(box(bounds))
    if style=="red":
        a,b,_=part.split()
        return ImageChops.subtract(a,b).point(lambda v:255 if v>35 else 0).convert("1")
    gray=part.convert("L")
    if style=="gray":return gray.point(lambda v:255 if v<190 else 0).convert("1")
    return gray.point(lambda v:255 if (v>155 if style=="light" else v<127) else 0).convert("1")

def signed(im,name):
    if im.mode!="RGB" or im.size!=(1920,1080):return False
    bounds,style,digest=REGIONS[name]
    return hashlib.sha256(mask(im,bounds,style).tobytes()).hexdigest()==digest

REGIONS={
    'taskbar-start':((35, 688, 70, 710), 'dark', '570f54e664b477075fe0c5c4e401625be3a0dc5a50903e0c4c2e8f65d0d1ea4d'),
    'taskbar-power':((1086, 687, 1104, 705), 'dark', '97304709b8c4c94d42cc667090b20d288344c1d9508681873a80c7429f9554b1'),
    'taskbar-bell-missed':((1056, 687, 1074, 705), 'dark', '7d85be03c9af4915364d130c85809a808a88f2c5e2c12a40db4e148b2a0dfc94'),
    'taskbar-bell':((1056, 687, 1074, 705), 'dark', '6dcab4a0a3f706778f4c82481f96829e7ec1f01935cdba6cac42dc2d772a7c6a'),
    'category-mayos':((117, 511, 169, 536), 'dark', '16345a18ea9674e099d6103aeda510e9f7242017283cdb9a084ba72be4536d56'),
    'appearance-tab':((534, 152, 606, 178), 'dark', 'cb7e7a63c6031112c60defc1666cf56b63493e464cad1e4b4b6e17fad4d4c6bc'),
    'about-session-complete':((779, 426, 1217, 452), 'dark', '4fecba4a49a9aadd36185ae2ac00913b1856d23b61fbce9e3a5e1c037ada4f98'),
    'iw-title':((289, 151, 448, 184), 'dark', '96c8601a28994d21be0418143f476a1ce060b14e588bc2059bcb8dc2643b8075'),
    'iw-action':((507, 253, 720, 278), 'dark', '1ed73e80ad63615e4b891906486be0fec1f34751d745f869784a95edd03ed66a'),
    'id-title':((291, 151, 489, 186), 'dark', 'b2b60af3f8c69793edb4398f780b60f98ccabbec5aa199f3574530bfd216d919'),
    'media32':((640, 280, 721, 303), 'dark', '0f05dbfed5c1abced432325a40a7a1b6d609e045c8cc64e22ec52b660d023cdf'),
    'media32-picked':((640, 280, 721, 303), 'light', 'bd5830d8e6e8d17276474226b08d9c2285481df1628f9b4880c667b5d03f8012'),
    'vda':((739, 280, 841, 303), 'dark', '508facffc1bdbb5c26f95676c604a5b63d609b9de5b79763855f9677af33afd4'),
    'vda-picked':((739, 280, 841, 303), 'light', '894efe35da0153afcb68e89d37c87b341de71c8187084814b2c7f2e8813005f1'),
    'radio':((466, 282, 485, 300), 'gray', 'f1875dd764a833a3bab4030ef25d45a0d4ea4ad533096d9e44dac48899f004b9'),
    'radio-picked':((466, 282, 485, 300), 'dark', '5cba0bf73f3e5059cb8df6658763749a16b401b17c00e498f21b8920fbc48cb2'),
    'part-title':((291, 151, 476, 186), 'dark', '6522582650fa2507be1a6a1fb124028ef7fade32da387fb9c425eab4a7f09fda'),
    'home1024':((672, 364, 764, 388), 'dark', '0e673ae98c99a90ac2c3eecf622628c527c1a67c544062c58ba0ce7e8cadbd77'),
    'confirm-title':((291, 151, 520, 186), 'dark', '3aafb99203d9fc8acc811eaeb2a0428b46167b60d5a93507c24b9cc6544cd89d'),
    'confirm-size':((950, 245, 1016, 268), 'dark', '63f80e0a105552f88fba0af18559d3c4435cac56a1a3ed4e196c8fdd4f049a4a'),
    'confirm-path':((872, 282, 938, 309), 'dark', '55111e7fb7a504c21bd6f51271e0fd2655054ed0e036f5cd599ff68d6daac134'),
    'confirm-home':((778, 319, 887, 344), 'dark', '282fc6773a95556910d59e3e7a60c9bc4ee70f4ee085431d9b90621ba972f11e'),
    'check-false':((454, 371, 467, 384), 'dark', '5a87c574316ee4d34e39098645d4d127c13e117ead716e1aeabd9892ea7fb521'),
    'check-true':((454, 371, 467, 384), 'dark', '5ec240e7ce770c17ac88b8a83aba1836d21053431e5ce9a067dd328983dbaffd'),
    'field-empty':((458, 433, 1019, 456), 'dark', 'c20d20b6bd0428a194a678099dbbfbbd304136f83ccfb21a3768a27e3ea3b737'),
    'field-active':((458, 433, 1019, 456), 'dark', 'f36f17fb4061eaa406c18cb2d7ecdb5806af9ea3246acd27e20b6cf7d97bcbf5'),
    'field-unfocused':((458, 433, 1019, 456), 'dark', '3ce5683123287176eeb84ac26fab2b12cad92800a57223693ad0022bd8c25a68'),
    'start-red':((940, 514, 1007, 537), 'red', '69a399c200d8808e97e4e506958cf30c810b8b7f0a2f77c19c90da20c5439d10'),
    'desktop-logo':((530, 331, 750, 390), 'light', '9554e9a7721d59c22b5d4b9b156b867b1db22a16c0c8ba9dfe86ce119140f169'),
    'about-menu':((117, 511, 229, 536), 'dark', '35a322df7ff09a54d76ca2c59c743195b5a036ff1617e099935d640a43b5403b'),
    'personal-entry':((49, 348, 125, 372), 'dark', '5cdb6f537aa0405dc40de30cb3ea7683bd13968e52eaef7ad6a160b87eb6345c'),
    'appearance-caption':((473, 189, 646, 215), 'dark', '15320bc01b86171969abfa1b1c37c7c49772a8385bfcd6763b447192a872bbe4'),
    'appearance-name':((565, 224, 708, 247), 'light', '65bf736ac170c48bff24f3383d53645e8c69948d6afe850950c84999114685fe'),
    'appearance-thumb':((485, 228, 553, 265), 'light', '13e8fae6d02bbbd1344cf3d04b59ad2ada7022c1f4e0fedad4dd7ad2b4731284'),
    'pty-tabs':((475, 163, 552, 183), 'light', '9af0979e199fc11ae61db9b9bfed331df56ca61d2ae17fc855dc473fcbbac723'),
    'mayshell-tab':((472, 163, 550, 183), 'dark', '48f4c8b4f7cabba18c0e58ebe124b6fec54d8920b21084a3497b0d69c7556952'),
    'pre-active':((321, 163, 409, 184), 'light', '2d6ac76760b71b271490a8b7735910a172c19761e63acd752b1c1e9aebc260b6'),
    'ordinary-footer':((307, 559, 447, 579), 'dark', '835fb0a57a621284aedb18ef4dcbd50326b048a7a42f537a43c682dbae22e039'),
    'prompt':((307, 200, 352, 223), 'light', '8569b5d5aacfbb4c19fb02ab2b4eb9610d570b1b9a7f3e0b193300f1be879f40'),
    'bell-title':((963, 453, 1049, 477), 'dark', 'b550645588a2f35f214c6b8a42ff40b5cbd368e7786dbfb8b08859a60ab6cc21'),
    'bell-failed':((964, 507, 1112, 529), 'dark', '72da96be8077eaeb21ca542078f3dfe618e795283c37f1093cd555d60c592c98'),
    'bell-open':((1114, 635, 1213, 657), 'dark', 'f2b7b45f7d658d18c5a2c87417034b0e5e989427c98d7dee3de4a011c1ba83fa'),
    'power-title':((965, 453, 1009, 477), 'dark', '042ab5b440d35f685bc38199bbe02a2f0fe784422e1443907bcdee4740491b19'),
    'power-warn':((963, 514, 1123, 535), 'dark', 'a46a0aed0594fe75f79c295de7668c3b7d9a0d071b10484add3a48180919788f'),
    'power-off':((1115, 559, 1190, 582), 'dark', 'a848a2a2d95f8765fd22726aadf61851dc60c165cc0295b946010ca9a508766c'),
}

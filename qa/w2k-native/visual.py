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
    'appearance-tab':((488, 204, 560, 230), 'dark', '57d7da7b6d8bfaa6bacb01ef497dbc05c2099ab752829f1727a4e8fa6414c2ad'),
    'about-session-complete':((686, 451, 1016, 477), 'dark', 'b9936f3dec6f23b5803b722328dc0ce7181db8f12805fdb5e9eb1862cd89ee61'),
    'iw-title':((239, 163, 398, 196), 'dark', 'e72d094b23f4911b497f8497fba3872c39094c88227b80c3f59ad0527065b823'),
    'iw-action':((507, 253, 720, 278), 'dark', '21e20378b08b61e7106d129eb491e5fecd69853f7931983acefd0999c5d2bff6'),
    'id-title':((241, 163, 439, 198), 'dark', '1ad2566e3e1ccf7368506221cb47a8ecd8ffc4de326172de5dc6293a29c12e02'),
    'media32':((640, 280, 721, 303), 'dark', '0f05dbfed5c1abced432325a40a7a1b6d609e045c8cc64e22ec52b660d023cdf'),
    'media32-picked':((640, 280, 721, 303), 'light', 'bd5830d8e6e8d17276474226b08d9c2285481df1628f9b4880c667b5d03f8012'),
    'vda':((739, 280, 841, 303), 'dark', '508facffc1bdbb5c26f95676c604a5b63d609b9de5b79763855f9677af33afd4'),
    'vda-picked':((739, 280, 841, 303), 'light', '894efe35da0153afcb68e89d37c87b341de71c8187084814b2c7f2e8813005f1'),
    'radio':((466, 282, 485, 300), 'gray', 'f1875dd764a833a3bab4030ef25d45a0d4ea4ad533096d9e44dac48899f004b9'),
    'radio-picked':((466, 282, 485, 300), 'dark', '5cba0bf73f3e5059cb8df6658763749a16b401b17c00e498f21b8920fbc48cb2'),
    'part-title':((241, 163, 426, 198), 'dark', '1f0ce4edac4ef3158aaf60881b1857c9acf7a9e51ddaa8a26d8f68fdeadf2599'),
    'home1024':((672, 364, 764, 388), 'dark', '0e673ae98c99a90ac2c3eecf622628c527c1a67c544062c58ba0ce7e8cadbd77'),
    'confirm-title':((241, 163, 470, 198), 'dark', '0847980fa4c83f5204ecb542cc23b5969dc443960f65159dbbefaa98ac64b701'),
    'confirm-size':((950, 245, 1016, 268), 'dark', 'b4cdd518ef59e3f86ef68b4ccde27dcb3461a678d81b9b032a4f24248b3b826d'),
    'confirm-path':((872, 282, 938, 309), 'dark', 'b6f2d2d45ee70aa3a9452fe7bbe6e557ff2ab5c46455f6cc9a48b2f0906647d2'),
    'confirm-home':((778, 319, 887, 344), 'dark', '33870b027e5a8f012daee021be7265d3e980a06facc22c1652fabea6c3e8ff92'),
    'check-false':((454, 371, 467, 384), 'dark', '5a87c574316ee4d34e39098645d4d127c13e117ead716e1aeabd9892ea7fb521'),
    'check-true':((454, 371, 467, 384), 'dark', '5ec240e7ce770c17ac88b8a83aba1836d21053431e5ce9a067dd328983dbaffd'),
    'field-empty':((458, 433, 1019, 456), 'dark', 'c20d20b6bd0428a194a678099dbbfbbd304136f83ccfb21a3768a27e3ea3b737'),
    'field-active':((458, 433, 1019, 456), 'dark', 'f36f17fb4061eaa406c18cb2d7ecdb5806af9ea3246acd27e20b6cf7d97bcbf5'),
    'field-unfocused':((458, 433, 1019, 456), 'dark', '3ce5683123287176eeb84ac26fab2b12cad92800a57223693ad0022bd8c25a68'),
    'start-red':((940, 514, 1007, 537), 'red', '69a399c200d8808e97e4e506958cf30c810b8b7f0a2f77c19c90da20c5439d10'),
    'desktop-logo':((530, 331, 750, 390), 'light', '9554e9a7721d59c22b5d4b9b156b867b1db22a16c0c8ba9dfe86ce119140f169'),
    'about-menu':((117, 511, 229, 536), 'dark', '35a322df7ff09a54d76ca2c59c743195b5a036ff1617e099935d640a43b5403b'),
    'personal-entry':((274, 317, 350, 341), 'dark', 'e5ca4a58e9401e4ff1980b6abb70d2fe0dedad318e4a10da60dea761a62c8e90'),
    'appearance-caption':((453, 241, 626, 267), 'dark', 'd46c3b655dda37ca7cfc815d2a11b9fd2890ff73c627d2177eed0acb91c4971f'),
    'appearance-name':((545, 278, 688, 301), 'light', 'e120853f951eebb9689d61352b6b9da5b19583dd6c170ed42d171e0d5eb243d4'),
    'appearance-thumb':((465, 281, 533, 318), 'light', '99a0284a0de5a263a51354c28af6086d9ed825cd8958bcc17fd330910b12b7ea'),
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

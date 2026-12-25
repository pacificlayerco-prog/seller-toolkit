"""Render Seller Toolkit v2 hero (1600x1000) from real Dec 25 smoke numbers."""
from PIL import Image, ImageDraw, ImageFont
W, H = 1600, 1000
BG, ORANGE, WHITE, MUTED, GREEN, AMBER = (18,20,38), (249,115,22), (255,255,255), (176,186,214), (134,239,172), (252,211,106)
img = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(img)
def font(sz, bold=True):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    return ImageFont.truetype(p, sz)
d.rectangle([0, 0, W, 14], fill=ORANGE)
d.text((70, 55), "Seller Toolkit", font=font(84), fill=WHITE)
d.text((70, 160), "35 seller tools for your agent  -  $9/mo", font=font(44), fill=AMBER)
rows = [
 ("Weekly order audit", "100 orders: net, DIM overbills, duplicate labels flagged", GREEN),
 ("Catalog shipping audit", "BULKY-LAMP: 14 lb billable vs 2 lb actual - DIM trap", GREEN),
 ("TagForge + listing health", '"garage organizer" shared by 3 of your own listings', WHITE),
 ("CSV preflight", "messy Etsy CSV in -> errors listed + cleaned file out", WHITE),
 ("3D print quote", "true cost $12.79, not the $3.96 filament-only number", WHITE),
 ("Store SEO / schema audit", "healthy page 98/A vs broken page 31/F (fictional examples)", WHITE),
]
y = 265
for title, line, color in rows:
    d.text((70, y), "✓", font=font(38), fill=GREEN)
    d.text((130, y), title, font=font(40), fill=color)
    d.text((130, y + 52), line, font=font(32, bold=False), fill=MUTED)
    y += 112
d.text((70, H - 62), "Etsy / eBay / Shopify  -  no scraping, no logins, nothing stored  -  fictional samples, real math",
       font=font(27, bold=False), fill=MUTED)
img.save(__file__.rsplit("/", 1)[0] + "/hero-v2-1600x1000.png")
print("saved hero-v2-1600x1000.png")

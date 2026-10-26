"""Offline place resolution and localized origin questions."""
import re
import unicodedata
from app.schemas.plan import Origin, PlanAction, Question, QuestionOption

EN_ORIGINS = {'ORG-0006':'Michi-no-Eki Ouchi', 'ORG-0001':'Michi-no-Eki Kisakata', 'ORG-0002':'Michi-no-Eki Chokai',
              'ORG-0003':'Hokodate Visitor Center', 'ORG-0004':'Apon Nishihama', 'ORG-0005':'Chokai Raptor Center'}


def normalize(text):
    s = unicodedata.normalize('NFKC',text).lower()
    s = ''.join(chr(ord(c)-0x60) if 'ァ'<=c<='ヶ' else c for c in s)
    return re.sub(r'[\s「」『』（）()・-]', '', s).replace('道の駅','').replace('michinoeki','')


def origin_label(o, lang):
    return o.display_name(lang) if lang=='en' else re.split('「',o.label)[0]


def resolve_place(text, data, lang='ja'):
    text = str(text).strip()
    if text.startswith('here:'):
        try:
            lat, lon = map(float,text[5:].split(','))
            if 37.5<=lat<=41.5 and 138.5<=lon<=142.5:
                return Origin(kind='here',label='your current location' if lang=='en' else '現在地',lat=lat,lon=lon)
        except ValueError:
            pass
        return None
    n = normalize(text)
    if not n:
        return None
    for o in data.origins:
        names = [o.label, re.split('「',o.label)[0], *re.findall('「([^」]+)」',o.label), EN_ORIGINS.get(o.id,''), o.name_en]
        if text == o.id or any(n == normalize(s) for s in names if s):
            return Origin(kind='station',ref=o.id,label=origin_label(o,lang),lat=o.lat,lon=o.lon)
    from app.usecases.planning.preferences import area_name
    sites = sorted(data.sites.values(),key=lambda site:site.id)
    matches = [site for site in sites if text==site.id or n in {normalize(site.name), normalize(site.name_en)}]
    if not matches:
        matches = [site for site in sites if n in {normalize(site.municipality),normalize(area_name(data,site.area,lang))}]
    if matches:
        # Areas have no single address: use the known point nearest their centroid,
        # retaining its name so the user can see the exact departure selected.
        lat = sum(site.lat for site in matches)/len(matches)
        lon = sum(site.lon for site in matches)/len(matches)
        site = min(matches,key=lambda site:((site.lat-lat)**2+(site.lon-lon)**2,site.id))
        return Origin(kind='place',ref=site.id,label=site.display_name(lang),lat=site.lat,lon=site.lon)
    return None


def origin_question(st, data, lang='ja', unavailable=False, unknown=None):
    text = 'Where will you set off from?' if lang=='en' else 'どこから出発しますか？'
    if unavailable:
        text = ("I couldn't get your location. Choose a nearby departure point or type a place name." if lang=='en' else
                '現在地が分かりませんでした。近くの出発点を選ぶか、地名を書いてください。')
    if unknown is not None:
        text = ("I couldn't find that place. Choose a nearby departure point or type a place name." if lang=='en' else
                f'「{unknown}」の場所が分かりませんでした。近くの出発点を選ぶか、地名を書いてください。')
    opts = [] if unavailable else [QuestionOption(label='Current location' if lang=='en' else '現在地',action=PlanAction(kind='chip',chip_id='origin:here'))]
    opts += [QuestionOption(label=origin_label(o,lang),action=PlanAction(kind='chip',chip_id='origin:'+o.id)) for o in data.origins if o.kind=='michinoeki']
    st.asked = list(dict.fromkeys([*st.asked,'origin']))
    for option in opts:
        option.answer = option.label
    return Question(key='origin',text=text,options=opts)


def stated_origin(text, data, lang='ja'):
    m = re.search(r'(.{1,160}?)から(?:出発|行く)',text)
    english = False
    if not m:
        m = re.search(r'\bfrom\s+(.{1,160}?)(?:[,.!?]|$)',text,re.I)
        english = True
    if not m:
        return None
    phrase = m[1].strip()
    found = resolve_place(phrase,data,lang)
    if found:
        return found
    from app.usecases.planning.preferences import area_name
    names = [name for o in data.origins for name in (o.label, re.split('「',o.label)[0], EN_ORIGINS.get(o.id,''))]
    names += [name for site in data.sites.values() for name in (site.name,site.municipality,area_name(data,site.area,lang))]
    n = normalize(phrase)
    for name in sorted(set(names),key=lambda name:(-len(normalize(name)),normalize(name),name)):
        alias = normalize(name)
        if alias and (n.startswith(alias) if english else n.endswith(alias)):
            found = resolve_place(name,data,lang)
            if found:
                return found
    return None


def device_origin(st, here, lang):
    from app.usecases.planning.intake import active
    if active(st) and st.origin is None and here and 37.5<=here.lat<=41.5 and 138.5<=here.lon<=142.5:
        st.origin = Origin(kind='here', label='your current location' if lang=='en' else '現在地',lat=here.lat,lon=here.lon,status='device')


def state_origin_label(origin, data, lang='ja'):
    if lang != 'en':
        return origin.label
    if origin.kind == 'here':
        return 'your current location'
    for candidate in data.origins:
        if candidate.id == origin.ref:
            return candidate.display_name(lang)
    if origin.ref in data.sites:
        return data.sites[origin.ref].display_name(lang)
    return origin.label

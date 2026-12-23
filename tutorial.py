"""One-time contextual lessons. The seen list is separate from the run."""
import json
import logging
import theme as t

LESSONS = {
    "mine": ("mine","Золотая шахта","Выберите золотую жилу",
             "Нажмите на значок руды на карте. Золото поступает только во время боя.",
             "Когда улучшать","Между волнами выберите шахту. Улучшение ускоряет добычу. Во время боя доступен овердрайв с риском перегрева."),
    "perk": ("light","Первый перк","Выберите одну карту",
             "Нажмите на карту или клавишу 1, 2 или 3. Выбор действует сразу. Разовые перки дают награду один раз.",
             "Список перков","Клавиша P открывает ваши усиления. Обновить варианты до выбора можно за золото."),
    "shop": ("gold","Торговец","Покупка за золото",
             "Нажмите на товар, чтобы купить его сразу. Каждый товар доступен один раз за подготовку.",
             "Проверьте срок","Клык усиливает бойцов до конца забега. Боевой эликсир действует одну волну. Выход без покупки бесплатный."),
    "boss": ("shield","Босс на поле","Защитите Трон",
             "Проверьте запас здоровья Трона. Если босс пройдёт, он нанесёт больше урона, чем обычный враг.",
             "Реликвия","Победите Хранителя реликвии, чтобы усилить атаки бойцов до конца забега."),
    "endless": ("arcane","Босс на поле","Следите за заклинанием",
             "Вверху карты видна подготовка заклинания. Нажмите Q во время подготовки, чтобы сорвать его.",
             "Выберите момент","Прерывание требует перезарядки. Сохраните его для опасного заклинания или призыва свиты."),
}


class Guide:
    def __init__(self,path=None):
        self.path=path
        self.active=None
        self.seen=set()
        if path and path.exists():
            try:
                data=json.loads(path.read_text("utf8"))
                if isinstance(data,list):
                    self.seen={k for k in data if isinstance(k,str) and k in LESSONS}
            except (OSError,ValueError):
                logging.warning("Cannot read tutorial progress")

    def enter(self,key):
        if key==self.active:
            return
        self.active=None
        if not key or key in self.seen:
            return
        self.active=key
        self.seen.add(key)
        if self.path:
            try:
                tmp=self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(sorted(self.seen)),"utf8")
                tmp.replace(self.path)
            except OSError:
                logging.warning("Cannot save tutorial progress")

    def draw(self,g):
        icon,title,heading,body,second,detail=LESSONS[self.active]
        g.draw_glyph(icon,(946,198),35)
        g.label(title,(975,183),t.TYPE_XL,t.GOLD,"title")
        y=234
        for name,text in ((heading,body),(second,detail)):
            g.label(name,(926,y),t.TYPE_MD,t.MINT,"bold")
            y=g.paragraph(text,926,y+24,301,t.TYPE_SM)+15

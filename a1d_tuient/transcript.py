from .markdown import render


class Transcript:
    def __init__(self, max_items=500):
        self.max_items = max_items
        self._cache = {}
        self._columns = None
        self.offset = 0
        self.fold = False
        self.detached = False
        self.items = {}
        self.follow = True
        self.anchor = None
        self.pending = None
        self.draft = ""
        self.preview = []
        self._layout_key = None
        self._layout = []
        self._generation = 0

    def merge(self, entries, *, older=False, newer=False):
        if not entries or (self.detached and not (older or newer)):
            return
        for entry in entries:
            cursor = entry["cursor"]
            if self.items.get(cursor) == entry:
                continue
            self.items[cursor] = entry
            self._cache.pop(cursor, None)
        excess = len(self.items) - self.max_items
        if excess > 0:
            if older:
                self.detached = True
            for cursor in sorted(self.items, reverse=older)[:excess]:
                del self.items[cursor]
                self._cache.pop(cursor, None)
        self._generation += 1

    def replace_latest(self, entries):
        if self.detached:
            return
        low = entries[0]["cursor"] if len(entries) == 100 else 0
        live = {item["cursor"] for item in entries}
        for cursor in list(self.items):
            if cursor >= low and cursor not in live:
                self.items.pop(cursor)
                self._cache.pop(cursor, None)
                self._generation += 1
        self.merge(entries)

    def reset(self):
        self.preview = []
        self.items.clear()
        self._cache.clear()
        self.detached = False
        self._generation += 1
        self.anchor = None
        self.follow = True

    def lines(self, columns):
        key = (columns, self.offset, self.fold, self._generation, self.pending, self.draft, self.preview)
        if key == self._layout_key:
            return self._layout
        if (columns, self.offset, self.fold) != self._columns:
            self._cache.clear()
            self._columns = (columns, self.offset, self.fold)
        items = [self.items[cursor] for cursor in sorted(self.items)]
        items.extend(self.preview)
        if self.pending is not None:
            items.append({"cursor": "pending", "role": "user", "content": self.pending})
            if self.draft:
                items.append({"cursor": "draft", "role": "assistant", "content": self.draft})
        rows = []
        for entry in items:
            cursor = entry["cursor"]
            if cursor in self._cache:
                rows.extend(self._cache[cursor])
                continue
            output = render(entry, columns, self.offset, self.fold)
            rendered = [(cursor, index, line, style) for index, (line, style) in enumerate(output)]
            if cursor in self.items:
                self._cache[cursor] = rendered
            rows.extend(rendered)
        self._layout_key, self._layout = key, rows
        return rows

    def top(self, rows, page):
        bottom = max(0, len(rows) - page)
        if self.follow:
            return bottom
        for index, row in enumerate(rows):
            if row[:2] == self.anchor:
                return min(index, bottom)
        for index, row in enumerate(rows):
            if self.anchor and row[0] == self.anchor[0]:
                return min(index, bottom)
        return 0

    def scroll(self, rows, page, amount):
        bottom = max(0, len(rows) - page)
        target = min(bottom, max(0, self.top(rows, page) + amount))
        self.follow = target == bottom and amount > 0
        self.anchor = rows[target][:2] if rows else None
        return target == 0

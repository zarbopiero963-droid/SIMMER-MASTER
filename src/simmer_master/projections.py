"""Shape of the records that the read tools publish, common to every provider."""


def page(limit, *, mode="none", offset=None, total=None, more=False, cursor=None):
    return dict(mode=mode, limit=limit, offset=offset, total=total,
                next_cursor=cursor, truncated=more)


def typed(name, records, paging):
    return dict(schema_id=name, records=records, status="available" if records else "empty_documented",
                result=None, page=paging)


def fields(**values):
    return [dict(field_id=k, kind=kind, value=value, unit=unit)
            for k, (kind, value, unit) in values.items() if value is not None]

-- 1. Клубы и их афиша: каждый клуб и число его опубликованных мероприятий (включая клубы с нулём), сортировка по убыванию.
SELECT
    c.name,
    COUNT(e.id) AS published
FROM clubs c
LEFT JOIN events e
    ON e.club_id = c.id
    AND e.status = 'published'
GROUP BY c.id, c.name
ORDER BY published DESC, c.name;

-- 2. Организаторы: каждый организатор и клубы, которые он ведёт, одной строкой через запятую по алфавиту.
SELECT
    u.full_name,
    STRING_AGG(c.name, ', ' ORDER BY c.name) AS clubs
FROM users u
JOIN club_organizers co ON co.user_id = u.id
JOIN clubs c ON c.id = co.club_id
WHERE u.role = 'organizer'
GROUP BY u.id, u.full_name
ORDER BY u.full_name;

-- 3. Активные студенты: пользователи с двумя и более активными записями на мероприятия и число этих записей.
SELECT
    u.full_name,
    COUNT(r.id) AS count
FROM users u
JOIN registrations r ON r.user_id = u.id
WHERE r.status = 'active'
GROUP BY u.id, u.full_name
HAVING COUNT(r.id) >= 2
ORDER BY count DESC, u.full_name;

-- 4. Загрузка аудиторий в ноябре 2026: суммарное время занятости (в часах с двумя знаками после запятой)
--    опубликованными мероприятиями и мероприятиями на модерации (отменённые не учитываются).
SELECT
    r.name,
    ROUND(
        COALESCE(
            SUM(EXTRACT(EPOCH FROM (e.ends_at - e.starts_at)) / 3600.0),
            0
        )::numeric,
        2
    ) AS hours
FROM rooms r
LEFT JOIN events e
    ON e.room_id = r.id
    AND e.status IN ('pending', 'published')
    AND e.starts_at >= timestamptz '2026-11-01 00:00+07'
    AND e.starts_at < timestamptz '2026-12-01 00:00+07'
GROUP BY r.id, r.name
ORDER BY hours DESC, r.name;

-- 5. Мероприятия с тегом «IT», отсортированные по времени начала.
SELECT
    e.id,
    e.title,
    e.starts_at,
    e.ends_at,
    e.status
FROM events e
JOIN event_tags et ON et.event_id = e.id
JOIN tags t ON t.id = et.tag_id
WHERE t.name = 'IT'
ORDER BY e.starts_at;

-- database/queries.sql
-- =====================
-- Advanced analytical queries for the Marathon Registration Portal.
-- All queries use the `marathon` schema.

SET search_path TO marathon;


-- ════════════════════════════════════════════════════════════
-- Q1. Total registrations per event (with revenue)
-- ════════════════════════════════════════════════════════════
SELECT
    e.event_id,
    e.name                                          AS event_name,
    e.city,
    e.distance_km,
    COUNT(r.registration_id)                        AS total_registrations,
    COUNT(r.registration_id) FILTER
        (WHERE r.payment_status = 'Paid')           AS paid_registrations,
    ROUND(SUM(r.amount_paid), 2)                    AS total_revenue,
    ROUND(AVG(r.amount_paid), 2)                    AS avg_registration_fee
FROM events e
LEFT JOIN registrations r ON e.event_id = r.event_id
GROUP BY e.event_id, e.name, e.city, e.distance_km
ORDER BY total_registrations DESC;


-- ════════════════════════════════════════════════════════════
-- Q2. Top 10 performers (fastest finish time per event)
-- ════════════════════════════════════════════════════════════
SELECT
    e.name                                          AS event_name,
    p.first_name || ' ' || COALESCE(p.last_name,'') AS full_name,
    p.city,
    p.gender,
    r.category,
    res.finish_time,
    res.finish_time_secs,
    res.pace_per_km,
    res.position_overall,
    RANK() OVER (
        PARTITION BY e.event_id
        ORDER BY res.finish_time_secs ASC
    )                                               AS event_rank
FROM results res
JOIN registrations r  ON res.registration_id = r.registration_id
JOIN participants  p  ON r.participant_id     = p.participant_id
JOIN events        e  ON r.event_id           = e.event_id
WHERE res.status = 'Finished'
ORDER BY event_rank, e.name
LIMIT 10;


-- ════════════════════════════════════════════════════════════
-- Q3. City-wise participation (with gender breakdown)
-- ════════════════════════════════════════════════════════════
SELECT
    p.city,
    COUNT(DISTINCT p.participant_id)                AS unique_participants,
    COUNT(r.registration_id)                        AS total_registrations,
    COUNT(r.registration_id) FILTER
        (WHERE p.gender = 'Male')                   AS male_count,
    COUNT(r.registration_id) FILTER
        (WHERE p.gender = 'Female')                 AS female_count,
    COUNT(r.registration_id) FILTER
        (WHERE p.gender = 'Non-Binary')             AS non_binary_count,
    ROUND(
        100.0 * COUNT(r.registration_id) FILTER (WHERE p.gender = 'Female')
        / NULLIF(COUNT(r.registration_id), 0), 1
    )                                               AS female_pct
FROM participants p
JOIN registrations r ON p.participant_id = r.participant_id
WHERE p.city IS NOT NULL
GROUP BY p.city
ORDER BY total_registrations DESC;


-- ════════════════════════════════════════════════════════════
-- Q4. Age distribution (buckets)
-- ════════════════════════════════════════════════════════════
SELECT
    CASE
        WHEN p.age BETWEEN 10  AND 17 THEN 'U18 (10–17)'
        WHEN p.age BETWEEN 18  AND 29 THEN 'Young Adult (18–29)'
        WHEN p.age BETWEEN 30  AND 39 THEN 'Adult (30–39)'
        WHEN p.age BETWEEN 40  AND 49 THEN 'Masters (40–49)'
        WHEN p.age BETWEEN 50  AND 59 THEN 'Senior (50–59)'
        ELSE                               'Veteran (60+)'
    END                                             AS age_group,
    COUNT(DISTINCT p.participant_id)                AS participants,
    COUNT(r.registration_id)                        AS registrations
FROM participants p
JOIN registrations r ON p.participant_id = r.participant_id
WHERE p.age IS NOT NULL
GROUP BY age_group
ORDER BY participants DESC;


-- ════════════════════════════════════════════════════════════
-- Q5. Running total of registrations (cumulative, per day)
--     Uses window function
-- ════════════════════════════════════════════════════════════
WITH daily AS (
    SELECT
        DATE_TRUNC('day', registration_date)::DATE  AS reg_day,
        COUNT(*)                                     AS daily_count
    FROM registrations
    WHERE registration_date IS NOT NULL
    GROUP BY reg_day
)
SELECT
    reg_day,
    daily_count,
    SUM(daily_count) OVER (ORDER BY reg_day
                           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
                                                    AS cumulative_registrations
FROM daily
ORDER BY reg_day;


-- ════════════════════════════════════════════════════════════
-- Q6. Participants with multiple event registrations
-- ════════════════════════════════════════════════════════════
SELECT
    p.participant_id,
    p.first_name || ' ' || COALESCE(p.last_name,'') AS full_name,
    p.email,
    p.city,
    COUNT(r.registration_id)                         AS events_registered,
    STRING_AGG(e.name, ' | ' ORDER BY e.date)        AS event_list
FROM participants p
JOIN registrations r ON p.participant_id = r.participant_id
JOIN events        e ON r.event_id       = e.event_id
GROUP BY p.participant_id, p.first_name, p.last_name, p.email, p.city
HAVING COUNT(r.registration_id) > 1
ORDER BY events_registered DESC;


-- ════════════════════════════════════════════════════════════
-- Q7. Event completion rate + average pace
-- ════════════════════════════════════════════════════════════
SELECT
    e.name                                           AS event_name,
    e.distance_km,
    COUNT(r.registration_id)                         AS registered,
    COUNT(res.result_id)                             AS started,
    COUNT(res.result_id) FILTER
        (WHERE res.status = 'Finished')              AS finished,
    ROUND(
        100.0 * COUNT(res.result_id) FILTER (WHERE res.status = 'Finished')
        / NULLIF(COUNT(res.result_id), 0), 1
    )                                                AS completion_pct,
    ROUND(AVG(res.finish_time_secs)/60.0, 1)         AS avg_finish_mins,
    ROUND(AVG(res.pace_per_km), 2)                   AS avg_pace_per_km
FROM events e
LEFT JOIN registrations r  ON e.event_id          = r.event_id
LEFT JOIN results       res ON r.registration_id   = res.registration_id
GROUP BY e.event_id, e.name, e.distance_km
ORDER BY e.date;


-- ════════════════════════════════════════════════════════════
-- Q8. Window: Rank participants within their category per event
-- ════════════════════════════════════════════════════════════
SELECT
    e.name                                           AS event_name,
    r.category,
    p.first_name || ' ' || COALESCE(p.last_name,'') AS full_name,
    res.finish_time,
    res.finish_time_secs,
    RANK()   OVER w                                  AS category_rank,
    LAG(res.finish_time_secs)  OVER w                AS prev_time_secs,
    res.finish_time_secs
      - LAG(res.finish_time_secs) OVER w             AS gap_to_prev_secs
FROM results res
JOIN registrations r  ON res.registration_id = r.registration_id
JOIN participants  p  ON r.participant_id     = p.participant_id
JOIN events        e  ON r.event_id           = e.event_id
WHERE res.status = 'Finished'
WINDOW w AS (
    PARTITION BY e.event_id, r.category
    ORDER BY res.finish_time_secs ASC
)
ORDER BY e.name, r.category, category_rank;


-- ════════════════════════════════════════════════════════════
-- Q9. Revenue analytics (monthly)
-- ════════════════════════════════════════════════════════════
SELECT
    TO_CHAR(registration_date, 'YYYY-MM')            AS month,
    COUNT(*)                                          AS registrations,
    ROUND(SUM(amount_paid), 2)                        AS gross_revenue,
    ROUND(SUM(amount_paid) FILTER
        (WHERE payment_status = 'Refunded'), 2)       AS refunded,
    ROUND(SUM(amount_paid) FILTER
        (WHERE payment_status = 'Paid'), 2)           AS net_revenue,
    SUM(SUM(amount_paid) FILTER (WHERE payment_status = 'Paid'))
        OVER (ORDER BY TO_CHAR(registration_date,'YYYY-MM')
              ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
                                                      AS cumulative_net_revenue
FROM registrations
WHERE registration_date IS NOT NULL
GROUP BY month
ORDER BY month;

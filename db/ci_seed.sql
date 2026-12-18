-- CI 合成种子数据（不依赖 Kaggle 原始 CSV，用于 GitHub Actions 与本地离线验证）
-- 数据设计：2018-08 已送达 6 单（销售额 1020），2018-07 已送达 2 单（销售额 240），1 单 canceled；
-- 品类：furniture / electronics / toys；2018-08 环比 Δ=+780，各品类贡献度 21.79% / 43.59% / 34.62%（无 >50% 主因素）。
TRUNCATE customers, sellers, category_translation, products, geolocation, orders, order_items, order_payments, order_reviews RESTART IDENTITY CASCADE;

INSERT INTO customers (customer_id, customer_unique_id, customer_zip_code_prefix, customer_city, customer_state) VALUES
('c1', 'u1', '01001', 'sao paulo', 'SP'),
('c2', 'u2', '20040', 'rio de janeiro', 'RJ'),
('c3', 'u3', '30110', 'belo horizonte', 'MG'),
('c4', 'u4', '01002', 'sao paulo', 'SP');

INSERT INTO sellers (seller_id, seller_zip_code_prefix, seller_city, seller_state) VALUES
('s1', '01001', 'sao paulo', 'SP'),
('s2', '20040', 'rio de janeiro', 'RJ');

INSERT INTO category_translation (product_category_name, product_category_name_english) VALUES
('moveis', 'furniture'),
('eletronicos', 'electronics'),
('brinquedos', 'toys');

INSERT INTO products (product_id, product_category_name, product_name_lenght, product_description_lenght, product_photos_qty, product_weight_g, product_length_cm, product_height_cm, product_width_cm) VALUES
('p1', 'moveis', 40, 200, 2, 5000, 30, 20, 10),
('p2', 'eletronicos', 35, 180, 3, 800, 25, 10, 8),
('p3', 'brinquedos', 30, 150, 1, 400, 20, 15, 12),
('p4', 'moveis', 45, 220, 2, 6000, 35, 22, 12);

INSERT INTO geolocation (geolocation_zip_code_prefix, geolocation_lat, geolocation_lng, geolocation_city, geolocation_state) VALUES
('01001', -23.55, -46.63, 'sao paulo', 'SP');

INSERT INTO orders (order_id, customer_id, order_status, order_purchase_timestamp, order_approved_at, order_delivered_carrier_date, order_delivered_customer_date, order_estimated_delivery_date) VALUES
('o1', 'c1', 'delivered', TIMESTAMP '2018-08-05 10:00:00', TIMESTAMP '2018-08-05 11:00:00', TIMESTAMP '2018-08-06 09:00:00', TIMESTAMP '2018-08-10 10:00:00', TIMESTAMP '2018-08-15 00:00:00'),
('o2', 'c2', 'delivered', TIMESTAMP '2018-08-10 09:00:00', TIMESTAMP '2018-08-10 10:00:00', TIMESTAMP '2018-08-11 09:00:00', TIMESTAMP '2018-08-16 10:00:00', TIMESTAMP '2018-08-20 00:00:00'),
('o3', 'c3', 'delivered', TIMESTAMP '2018-08-15 14:00:00', TIMESTAMP '2018-08-15 15:00:00', TIMESTAMP '2018-08-16 09:00:00', TIMESTAMP '2018-08-25 10:00:00', TIMESTAMP '2018-08-22 00:00:00'),
('o4', 'c1', 'delivered', TIMESTAMP '2018-08-20 08:00:00', TIMESTAMP '2018-08-20 09:00:00', TIMESTAMP '2018-08-21 09:00:00', TIMESTAMP '2018-08-24 10:00:00', TIMESTAMP '2018-08-28 00:00:00'),
('o5', 'c4', 'delivered', TIMESTAMP '2018-08-25 16:00:00', TIMESTAMP '2018-08-25 17:00:00', TIMESTAMP '2018-08-26 09:00:00', TIMESTAMP '2018-09-01 10:00:00', TIMESTAMP '2018-08-30 00:00:00'),
('o6', 'c2', 'delivered', TIMESTAMP '2018-08-28 12:00:00', TIMESTAMP '2018-08-28 13:00:00', TIMESTAMP '2018-08-29 09:00:00', TIMESTAMP '2018-09-02 10:00:00', TIMESTAMP '2018-09-05 00:00:00'),
('o7', 'c1', 'delivered', TIMESTAMP '2018-07-10 10:00:00', TIMESTAMP '2018-07-10 11:00:00', TIMESTAMP '2018-07-11 09:00:00', TIMESTAMP '2018-07-15 10:00:00', TIMESTAMP '2018-07-20 00:00:00'),
('o8', 'c2', 'delivered', TIMESTAMP '2018-07-20 10:00:00', TIMESTAMP '2018-07-20 11:00:00', TIMESTAMP '2018-07-21 09:00:00', TIMESTAMP '2018-07-26 10:00:00', TIMESTAMP '2018-07-30 00:00:00'),
('o9', 'c3', 'canceled', TIMESTAMP '2018-07-25 10:00:00', NULL, NULL, NULL, TIMESTAMP '2018-08-01 00:00:00');

INSERT INTO order_items (order_id, order_item_id, product_id, seller_id, shipping_limit_date, price, freight_value) VALUES
('o1', 1, 'p1', 's1', TIMESTAMP '2018-08-08 00:00:00', 100.00, 10.00),
('o2', 1, 'p2', 's1', TIMESTAMP '2018-08-13 00:00:00', 200.00, 20.00),
('o3', 1, 'p3', 's2', TIMESTAMP '2018-08-18 00:00:00', 150.00, 15.00),
('o4', 1, 'p1', 's1', TIMESTAMP '2018-08-23 00:00:00', 100.00, 10.00),
('o4', 2, 'p4', 's1', TIMESTAMP '2018-08-23 00:00:00', 50.00, 5.00),
('o5', 1, 'p2', 's2', TIMESTAMP '2018-08-28 00:00:00', 300.00, 30.00),
('o6', 1, 'p3', 's1', TIMESTAMP '2018-08-31 00:00:00', 120.00, 12.00),
('o7', 1, 'p1', 's1', TIMESTAMP '2018-07-13 00:00:00', 80.00, 8.00),
('o8', 1, 'p2', 's2', TIMESTAMP '2018-07-23 00:00:00', 160.00, 16.00),
('o9', 1, 'p1', 's1', TIMESTAMP '2018-07-28 00:00:00', 90.00, 9.00);

INSERT INTO order_payments (order_id, payment_sequential, payment_type, payment_installments, payment_value) VALUES
('o1', 1, 'credit_card', 2, 110.00),
('o2', 1, 'credit_card', 1, 220.00),
('o3', 1, 'boleto', 1, 165.00),
('o4', 1, 'credit_card', 1, 165.00),
('o5', 1, 'credit_card', 3, 330.00),
('o6', 1, 'boleto', 1, 132.00),
('o7', 1, 'credit_card', 1, 88.00),
('o8', 1, 'credit_card', 1, 176.00),
('o9', 1, 'voucher', 1, 99.00);

INSERT INTO order_reviews (review_id, order_id, review_score, review_comment_title, review_comment_message, review_creation_date, review_answer_timestamp) VALUES
('r1', 'o1', 5, 'ok', 'good', TIMESTAMP '2018-08-11 00:00:00', TIMESTAMP '2018-08-12 00:00:00'),
('r2', 'o2', 4, 'ok', 'fine', TIMESTAMP '2018-08-17 00:00:00', TIMESTAMP '2018-08-18 00:00:00'),
('r3', 'o3', 2, 'late', 'too late', TIMESTAMP '2018-08-26 00:00:00', TIMESTAMP '2018-08-27 00:00:00'),
('r4', 'o4', 5, 'ok', 'great', TIMESTAMP '2018-08-25 00:00:00', TIMESTAMP '2018-08-26 00:00:00'),
('r5', 'o5', 1, 'bad', 'broken', TIMESTAMP '2018-09-02 00:00:00', TIMESTAMP '2018-09-03 00:00:00'),
('r6', 'o6', 4, 'ok', 'good', TIMESTAMP '2018-09-03 00:00:00', TIMESTAMP '2018-09-04 00:00:00'),
('r7', 'o7', 5, 'ok', 'good', TIMESTAMP '2018-07-16 00:00:00', TIMESTAMP '2018-07-17 00:00:00'),
('r8', 'o8', 3, 'mid', 'average', TIMESTAMP '2018-07-27 00:00:00', TIMESTAMP '2018-07-28 00:00:00'),
('r9', 'o9', 1, 'bad', 'canceled', TIMESTAMP '2018-07-26 00:00:00', TIMESTAMP '2018-07-27 00:00:00');

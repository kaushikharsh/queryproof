-- Generated sample shop. Several useful indexes are missing on purpose.
SELECT setseed(0.42);
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE customers (
  id int PRIMARY KEY, email text NOT NULL, full_name text NOT NULL, phone text NOT NULL,
  country text NOT NULL, city text NOT NULL, created_at timestamptz NOT NULL);
COMMENT ON TABLE customers IS 'People who have signed up. Email, name and phone are private.';
INSERT INTO customers
SELECT i, 'user' || i || '@example.com', 'Customer ' || i, '+00 ' || lpad(i::text, 8, '0'),
  (ARRAY['IN','US','DE','GB','FR','BR','JP','AU'])[1 + floor(8 * random() ^ 2)::int],
  'City ' || floor(random() * 2000)::int,
  timestamptz '2023-01-01 00:00+00' + random() * interval '1095 days'
FROM generate_series(1, 80000) i;

CREATE TABLE products (
  id int PRIMARY KEY, sku text NOT NULL, name text NOT NULL, category text NOT NULL,
  price_cents int NOT NULL, active boolean NOT NULL, attributes jsonb NOT NULL);
INSERT INTO products
SELECT i, 'SKU-' || lpad(i::text, 6, '0'),
  (ARRAY['Oak','Steel','Linen','Glass','Copper','Wool','Clay','Pine'])[1 + floor(random() * 8)::int] || ' ' ||
  (ARRAY['Lamp','Chair','Table','Mug','Rug','Shelf','Clock','Vase'])[1 + floor(random() * 8)::int] || ' ' || md5(i::text),
  (ARRAY['lighting','seating','tables','kitchen','textiles','storage','decor','garden'])[1 + floor(random() * 8)::int],
  500 + floor(random() * 50000)::int, random() < 0.9,
  jsonb_build_object('color', (ARRAY['red','blue','green','black','white'])[1 + floor(random() * 5)::int],
                     'weight_g', floor(random() * 9000)::int, 'batch', floor(random() * 3000)::int)
FROM generate_series(1, 120000) i;

CREATE TABLE orders (
  id int PRIMARY KEY, customer_id int NOT NULL REFERENCES customers, status text NOT NULL,
  created_at timestamptz NOT NULL, total_cents int NOT NULL, shipping_country text NOT NULL, coupon text);
INSERT INTO orders
SELECT i, 1 + floor(random() * 80000)::int,
  CASE WHEN r < 0.90 THEN 'delivered' WHEN r < 0.96 THEN 'shipped' WHEN r < 0.99 THEN 'pending' ELSE 'refunded' END,
  timestamptz '2023-01-01 00:00+00' + (i / 300000.0) * interval '1095 days', 1000 + floor(random() * 90000)::int,
  (ARRAY['IN','US','DE','GB','FR','BR','JP','AU'])[1 + floor(random() * 8)::int],
  CASE WHEN random() < 0.05 THEN 'SAVE' || floor(random() * 500)::int END
FROM (SELECT i, random() r FROM generate_series(1, 300000) i) s;

CREATE TABLE order_items (
  id int PRIMARY KEY, order_id int NOT NULL REFERENCES orders, product_id int NOT NULL REFERENCES products,
  quantity int NOT NULL, price_cents int NOT NULL);
INSERT INTO order_items
SELECT i, 1 + floor(random() * 300000)::int, 1 + floor(random() * 120000)::int,
  1 + floor(random() * 5)::int, 500 + floor(random() * 50000)::int
FROM generate_series(1, 750000) i;

CREATE TABLE events (
  id int PRIMARY KEY, customer_id int NOT NULL REFERENCES customers, kind text NOT NULL,
  created_at timestamptz NOT NULL, path text NOT NULL, payload jsonb NOT NULL);
INSERT INTO events
SELECT i, 1 + floor(random() * 80000)::int,
  (ARRAY['view','view','view','view','view','search','search','add_to_cart','checkout'])[1 + floor(random() * 9)::int],
  timestamptz '2025-01-01 00:00+00' + (i / 400000.0) * interval '365 days',
  '/p/' || floor(random() * 120000)::int,
  jsonb_build_object('session', floor(random() * 100000)::int, 'device', (ARRAY['ios','android','web'])[1 + floor(random() * 3)::int])
FROM generate_series(1, 400000) i;

CREATE TABLE reviews (
  id int PRIMARY KEY, product_id int NOT NULL REFERENCES products, customer_id int NOT NULL REFERENCES customers,
  rating int NOT NULL, created_at timestamptz NOT NULL, body text NOT NULL);
INSERT INTO reviews
SELECT i, 1 + floor(random() * 120000)::int, 1 + floor(random() * 80000)::int, 1 + floor(random() * 5)::int,
  timestamptz '2023-01-01 00:00+00' + random() * interval '1095 days', 'Review text ' || md5(i::text)
FROM generate_series(1, 400000) i;

CREATE INDEX events_created_at_idx ON events (created_at);
CREATE INDEX reviews_product_id_idx ON reviews (product_id);
CREATE INDEX products_category_idx ON products (category);

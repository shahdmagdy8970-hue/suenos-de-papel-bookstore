USE bookstore_db;

INSERT INTO users (full_name, email, password_hash, role, address) VALUES
('Admin Store', 'admin@bookstore.local', '$2b$12$examplehashadmin0000000000000000000000000000000000000000', 'ADMIN', 'Alexandria, Egypt'),
('Salma Khaled', 'salma@bookstore.local', '$2b$12$examplehashuser1000000000000000000000000000000000000000', 'CUSTOMER', 'Smouha, Alexandria'),
('Nadia Hassan', 'nadia@bookstore.local', '$2b$12$examplehashuser2000000000000000000000000000000000000000', 'CUSTOMER', 'Stanley, Alexandria');

INSERT INTO categories (name) VALUES
('Computer Science'),
('Engineering'),
('Fiction'),
('History');

INSERT INTO suppliers (name, contact_email, phone) VALUES
('Dar Al-Kitab', 'orders@daralkitab.local', '+201000000001'),
('Global Tech Press', 'sales@globaltech.local', '+201000000002');

INSERT INTO books (isbn, title, author, category_id, supplier_id, price, stock_qty, reorder_level, is_active) VALUES
('9780134685991', 'Effective Java', 'Joshua Bloch', 1, 2, 650.00, 12, 5, TRUE),
('9780321193681', 'Database Systems', 'Ramez Elmasri', 1, 2, 780.00, 3, 5, TRUE),
('9780132350884', 'Clean Code', 'Robert C. Martin', 1, 2, 600.00, 8, 4, TRUE),
('9780073380797', 'Signals and Systems', 'Alan V. Oppenheim', 2, 1, 550.00, 2, 5, TRUE),
('9780140449136', 'Crime and Punishment', 'Fyodor Dostoevsky', 3, 1, 320.00, 15, 5, TRUE),
('9780062316097', 'Sapiens', 'Yuval Noah Harari', 4, 1, 450.00, 4, 5, TRUE);

INSERT INTO promo_codes (code, discount_pct, expires_at, max_uses, used_count, is_active) VALUES
('BOOK10', 10.00, '2027-12-31 23:59:59', 50, 1, TRUE),
('OLD20', 20.00, '2024-01-01 00:00:00', 10, 10, FALSE);

INSERT INTO orders (customer_id, promo_id, subtotal, discount_amount, total_amount, status) VALUES
(2, 1, 1250.00, 125.00, 1125.00, 'PAID');

INSERT INTO order_items (order_id, book_id, quantity, unit_price) VALUES
(1, 1, 1, 650.00),
(1, 3, 1, 600.00);

INSERT INTO supplier_orders (supplier_id, status, confirmed_at) VALUES
(2, 'PENDING', NULL),
(1, 'CONFIRMED', '2026-12-10 14:30:00');

INSERT INTO supplier_order_items (sup_order_id, book_id, quantity, unit_cost) VALUES
(1, 2, 10, 500.00),
(1, 4, 8, 380.00),
(2, 6, 5, 290.00);
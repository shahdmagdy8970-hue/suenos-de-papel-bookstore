# Sueños de Papel

An online bookstore built for a database course with Flask and MySQL.

![Home page](screenshots/home.png)

## Features

**Customers**
- Sign up and log in with a Gmail address, reset a forgotten password by email
- Search and filter books, view details, ratings and reviews
- Wishlist, cart, promo codes and order history
- In-site and email notifications (Arabic and English) when an order is sent to shipping or cancelled
- Profile with photo, address and password change

**Admins**
- Add, edit, hide and show books, with cover images
- Add categories and publishers
- Handle customer orders: send to shipping or cancel (stock is returned)
- Supplier orders, promo codes, low-stock alerts and sales reports

## Screenshots

| Books | Login |
|---|---|
| ![Books](screenshots/books.png) | ![Login](screenshots/login.png) |

![Admin dashboard](screenshots/admin.png)

### Profile
<img src="screenshots/profile.png" alt="Profile page" width="500">

## Tech stack
Python, Flask, MySQL (PyMySQL), HTML, CSS, JavaScript, bcrypt

## Setup

1. Install the packages (inside `website`):
   ```bash
   pip install -r requirements.txt
   ```
2. Run the SQL files on MySQL in this order: `database_DDL.sql`, `database_DML.sql`, `Script-5.sql`, `Script-4.sql`.
3. Create `website/.env`:
   ```dotenv
   SECRET_KEY=change-me
   DB_HOST=127.0.0.1
   DB_PORT=3306
   DB_USER=root
   DB_PASSWORD=your-password
   DB_NAME=bookstore_db
   # optional, for emails
   MAIL_USER=your-address@gmail.com
   MAIL_APP_PASSWORD=your-app-password
   ```
4. Start the site:
   ```bash
   cd website
   python app.py
   ```
   Open http://127.0.0.1:5000. On first run the app adds the extra columns and tables it needs.
5. To make an admin, sign up, then run:
   ```sql
   UPDATE users SET role = 'ADMIN' WHERE email = 'your-address@gmail.com';
   ```

## Database
Main tables: `users`, `books`, `categories`, `suppliers`, `cart_items`, `orders`, `order_items`, `promo_codes`, `supplier_orders`, `supplier_order_items`. Added by the app: `wishlist`, `reviews`, `notifications`.

## Notes
This is a course project: there is no real payment or shipping integration. Never commit `.env`.

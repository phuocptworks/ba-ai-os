-- SPDX-License-Identifier: MIT
PRAGMA foreign_keys = ON;
CREATE TABLE customers (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL CHECK(length(name) > 0),
 address TEXT NOT NULL CHECK(length(address) > 0)
);
CREATE TABLE technicians (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL,
 specialty TEXT NOT NULL CHECK(specialty IN ('FRIDGE','WASHER','AIRCON'))
);
CREATE TABLE service_orders (
 id INTEGER PRIMARY KEY,
 customer_id INTEGER NOT NULL REFERENCES customers(id),
 technician_id INTEGER NOT NULL REFERENCES technicians(id),
 status TEXT NOT NULL CHECK(status IN ('BOOKED','ASSIGNED','DONE','CANCELLED')),
 fee_vnd INTEGER NOT NULL CHECK(fee_vnd >= 0),
 slot TEXT NOT NULL
);

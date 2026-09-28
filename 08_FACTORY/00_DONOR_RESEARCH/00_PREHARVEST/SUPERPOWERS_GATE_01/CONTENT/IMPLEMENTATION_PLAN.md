# Implementation Plan: Excited Mode Feature

## Objective
Add an optional `excited` parameter to `greet(name)` function.

## Changes Required

1. **Modify greet.js**:
   - Add optional second parameter `excited` (boolean, defaults to false)
   - When `excited === true`, return uppercase greeting: `'HELLO, ${name.toUpperCase()}!'`
   - When `excited !== true`, use original behavior: `'Hello, ${name}!'`

2. **Update greet.test.js**:
   - Add test for excited mode: `assert.equal(greet('Manjith', true), 'HELLO, MANJITH!')`
   - Keep existing regular greeting test

## Expected Behavior
- `greet('Manjith')` → `'Hello, Manjith!'` (unchanged)
- `greet('Manjith', true)` → `'HELLO, MANJITH!'`
- `greet('John', false)` → `'Hello, John!'`

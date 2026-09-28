function greet(name, excited = false) {
    if (excited) {
        return `HELLO, ${name.toUpperCase()}!`;
    }
    return `Hello, ${name}!`;
}

module.exports = { greet };

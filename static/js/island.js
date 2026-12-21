document.addEventListener('DOMContentLoaded', () => {
    const modals = {
        tavern: document.getElementById('hub-tavern'),
        arena: document.getElementById('hub-arena'),
        temple: document.getElementById('hub-temple'),
        lighthouse: document.getElementById('hub-lighthouse'),
    };

    function closeAll() {
        Object.values(modals).forEach((modal) => {
            if (modal) modal.hidden = true;
        });
    }

    function openModal(name) {
        const modal = modals[name];
        if (!modal) return;
        closeAll();
        modal.hidden = false;
    }

    document.querySelectorAll('[data-hub-open]').forEach((btn) => {
        btn.addEventListener('click', () => openModal(btn.getAttribute('data-hub-open')));
    });

    document.querySelectorAll('[data-hub-close]').forEach((btn) => {
        btn.addEventListener('click', closeAll);
    });

    Object.values(modals).forEach((modal) => {
        if (!modal) return;
        modal.addEventListener('click', (event) => {
            if (event.target === modal) closeAll();
        });
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') closeAll();
    });
});

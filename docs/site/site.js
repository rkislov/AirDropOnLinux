const viewer = document.querySelector('dialog');
if (viewer.showModal) {
    for (const link of document.querySelectorAll('.gallery a, .desktop-shot')) {
        link.addEventListener('click', event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            const image = viewer.querySelector('img');
            image.src = link.href;
            image.alt = link.querySelector('img').alt;
            viewer.showModal();
        });
    }
    viewer.addEventListener('click', event => {
        if (event.target === viewer) viewer.close();
    });
}

const migration = document.querySelector('#migration');
function openMigration() {
    if (location.hash === '#migration') migration.open = true;
}
document.querySelector('a[href="#migration"]').addEventListener('click', () => migration.open = true);
window.addEventListener('hashchange', openMigration);
openMigration();

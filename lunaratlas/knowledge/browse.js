(() => {
  'use strict';
  const $ = (selector) => document.querySelector(selector);
  const SECTIONS = [
    ['overview', 'Overview'], ['geology', 'Geology'],
    ['history', 'History'], ['did_you_know', 'Did you know?'],
  ];
  let data, catalogue, catalogueById, articlesById, indexed;
  let selectedId = null;
  let visibleLimit = 120;

  function node(tag, className, text) {
    const out = document.createElement(tag);
    if (className) out.className = className;
    if (text !== undefined) out.textContent = text;
    return out;
  }

  function sourceLink(id, label) {
    const source = data.sources[id];
    const link = node('a', 'source-link', label || source.title);
    link.href = source.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.title = source.publisher + ' · ' + source.title;
    return link;
  }

  function claimNode(claim) {
    const box = node('div', 'claim');
    box.append(node('p', '', claim.text));
    const refs = node('div', 'refs');
    for (const id of claim.source_ids) refs.append(sourceLink(id));
    box.append(refs);
    return box;
  }

  function imageCard(image) {
    const card = node('article', 'media-card');
    const imageLink = node('a', 'image-link');
    imageLink.href = image.image_url;
    imageLink.target = '_blank';
    imageLink.rel = 'noopener noreferrer';
    imageLink.setAttribute('aria-label', 'Open image: ' + image.title);
    const picture = node('img');
    picture.src = image.image_url;
    picture.alt = image.title;
    picture.loading = 'lazy';
    picture.decoding = 'async';
    imageLink.append(picture);
    card.append(imageLink);
    const body = node('div', 'media-body');
    body.append(node('h4', '', image.title));
    const dl = node('dl');
    for (const [term, value] of [
      ['Mission', image.mission], ['Captured', image.acquired_on], ['Credit', image.credit_line],
    ]) {
      dl.append(node('dt', '', term), node('dd', '', value));
    }
    body.append(dl, node('p', '', image.view_note), sourceLink(image.source_id, 'Image source and context'));
    card.append(body);
    return card;
  }

  function catalogueFacts(feature) {
    const box = node('section', 'catalogue-facts');
    box.append(node('h3', '', 'IAU / USGS Gazetteer facts'));
    const dl = node('dl');
    const latitude = Math.abs(feature.latitude_deg).toFixed(3) + '° ' + (feature.latitude_deg < 0 ? 'S' : 'N');
    const longitude = Math.abs(feature.longitude_deg_east).toFixed(3) + '° ' + (feature.longitude_deg_east < 0 ? 'W' : 'E');
    const facts = [
      ['Feature type', feature.feature_type],
      ['Position', latitude + ', ' + longitude],
      ['Size', feature.diameter_km ? feature.diameter_km.toLocaleString(undefined, { maximumFractionDigits: 2 }) + ' km' : 'Not listed'],
      ['Name origin', feature.naming_origin],
      ['IAU approval', feature.approval_status + ' · ' + feature.approved_on],
    ];
    for (const [term, value] of facts) dl.append(node('dt', '', term), node('dd', '', value));
    box.append(dl);
    const link = node('a', 'source-link', 'Open this feature in the IAU Gazetteer');
    link.href = feature.source_url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    box.append(link);
    return box;
  }

  function renderDetail(feature) {
    const article = articlesById.get(feature.iau_id);
    const main = $('#detail');
    const top = node('div', 'detail-top');
    const title = node('div');
    title.append(node('p', 'eyebrow', article ? 'Lunar feature · researched article' : 'Lunar feature · IAU catalogue'));
    title.append(node('h2', '', feature.name));
    top.append(title, node('span', 'id-badge', 'IAU ' + feature.iau_id));

    const grid = node('div', 'article-grid');
    const story = node('div', 'story');
    if (article) {
      for (const [key, label] of SECTIONS) {
        const section = node('section', key === 'did_you_know' ? 'section did-you-know' : 'section');
        section.append(node('h3', '', label));
        for (const claim of article.sections[key]) section.append(claimNode(claim));
        story.append(section);
      }
    } else {
      const pending = node('div', 'article-pending');
      pending.append(node('strong', '', 'Research article not added yet'));
      pending.append(node('span', '', 'The Gazetteer facts above are available for this feature. A geology, history and Did you know? article will appear here only after its claims have been checked against scientific sources.'));
      story.append(pending);
    }
    grid.append(story);

    const media = node('aside', 'media');
    media.append(node('h3', '', 'Mission views'));
    media.append(node('p', 'media-intro', 'Different perspectives from scientific missions. Capture dates and published credits come from each linked source.'));
    if (article?.images.length) {
      const cards = node('div', 'media-cards');
      for (const image of article.images) cards.append(imageCard(image));
      media.append(cards);
    } else {
      media.append(node('p', 'no-images', 'No image with a verified capture date and credit has been added for this feature yet.'));
    }
    grid.append(media);
    main.replaceChildren(top, catalogueFacts(feature), grid, node('p', 'data-note', 'Catalogue facts come from the IAU/USGS source snapshot. Research claims have their own source links. Image credits are the source’s published attribution; they do not establish legal ownership.'));
    document.title = feature.name + ' · LunarAtlas knowledge';
  }

  function searchText(feature, article) {
    return [feature.name, feature.feature_type, feature.naming_origin,
      ...(article ? Object.values(article.sections).flat().map((item) => item.text) : [])].join(' ').toLocaleLowerCase();
  }

  function filteredFeatures() {
    const query = $('#search').value.trim().toLocaleLowerCase();
    const withImages = $('#has-images').checked;
    const articlesOnly = $('#articles-only').checked;
    return indexed.filter((item) => (!query || item.search.includes(query)) &&
      (!articlesOnly || item.article) && (!withImages || item.article?.images.length));
  }

  function renderList() {
    if (!indexed) return;
    const features = filteredFeatures();
    $('#result-count').textContent = features.length.toLocaleString() + (features.length === 1 ? ' feature' : ' features');
    const list = $('#feature-list');
    list.replaceChildren();
    if (!features.length) {
      list.append(node('p', 'empty-list', 'No feature matches this search and filters.'));
      return;
    }
    for (const { feature, article } of features.slice(0, visibleLimit)) {
      const button = node('button', 'feature-button');
      button.type = 'button';
      button.setAttribute('aria-current', String(feature.iau_id === selectedId));
      const label = node('span');
      label.append(node('span', 'feature-name', feature.name));
      label.append(node('small', '', article ? 'Research article' + (article.images.length ? ' · ' + article.images.length + ' mission views' : '') : feature.feature_type));
      button.append(label, node('code', '', '#' + feature.iau_id));
      button.addEventListener('click', () => {
        location.hash = 'feature-' + feature.iau_id;
        if (selectedId === feature.iau_id) {
          renderDetail(feature);
          $('#detail').scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
      list.append(button);
    }
    if (features.length > visibleLimit) {
      const more = node('button', 'list-more', 'Show next 120 · ' + (features.length - visibleLimit).toLocaleString() + ' remaining');
      more.type = 'button';
      more.addEventListener('click', () => { visibleLimit += 120; renderList(); });
      list.append(more);
    }
  }

  function selectFromHash(scrollToDetail = false) {
    const id = Number(location.hash.match(/^#feature-(\d+)$/)?.[1]);
    const feature = catalogueById.get(id) || catalogueById.get(data.features[0]?.iau_id) || catalogue.features[0];
    if (!feature) return;
    selectedId = feature.iau_id;
    renderDetail(feature);
    renderList();
    if (scrollToDetail) $('#detail').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function resetList() { visibleLimit = 120; renderList(); }
  $('#search').addEventListener('input', resetList);
  $('#articles-only').addEventListener('change', resetList);
  $('#has-images').addEventListener('change', resetList);
  document.addEventListener('keydown', (event) => {
    if (event.key === '/' && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
      event.preventDefault();
      $('#search').focus();
    }
  });
  window.addEventListener('hashchange', () => { if (data) selectFromHash(true); });
  function load(path) {
    return fetch(path, { cache: 'no-store' })
      .then((response) => { if (!response.ok) throw new Error(path + ': HTTP ' + response.status); return response.json(); });
  }
  Promise.all([load('/feature_articles.json'), load('/catalogue.json')])
    .then(([articles, fullCatalogue]) => {
      data = articles;
      catalogue = fullCatalogue;
      catalogueById = new Map(catalogue.features.map((feature) => [feature.iau_id, feature]));
      articlesById = new Map(data.features.map((article) => [article.iau_id, article]));
      indexed = catalogue.features.map((feature) => {
        const article = articlesById.get(feature.iau_id);
        return { feature, article, search: searchText(feature, article) };
      }).sort((a, b) => Number(Boolean(b.article)) - Number(Boolean(a.article)) || a.feature.name.localeCompare(b.feature.name));
      selectFromHash();
    })
    .catch((error) => { $('#detail').replaceChildren(node('p', 'error', 'Could not load the feature database: ' + error.message)); $('#result-count').textContent = 'Unavailable'; });
})();

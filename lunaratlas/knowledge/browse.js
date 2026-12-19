(() => {
  'use strict';
  const $ = (selector) => document.querySelector(selector);
  const SECTIONS = [
    ['overview', 'Overview'], ['geology', 'Geology'],
    ['history', 'History'], ['did_you_know', 'Did you know?'],
  ];
  let data, catalogue, catalogueById, articlesById, curatedById, locationsById, indexed;
  // An LROC observation's number without its camera (L/R) and product (E/C) letters: the location layers use EDR
  // (…LE/…RE) or CDR (…LC/…RC) IDs, and a curated record's camera letter is not reliable yet.
  const OBSERVATION = /^M(\d+)[LR][EC]$/;
  let selectedId = null;
  let visibleLimit = 120;

  function node(tag, className, text) {
    const out = document.createElement(tag);
    if (className) out.className = className;
    if (text !== undefined) out.textContent = text;
    return out;
  }

  function observationNumber(id) {
    const match = OBSERVATION.exec(id || '');
    return match ? match[1] : null;
  }

  // Curated views first, then location matches. Each LROC observation appears once per feature: a location match
  // whose number a curated view (or an earlier location match) already has is left out; curated always wins. The
  // app's viewer applies the same rule (atlas_knowledge.Bundle.images), so both list the same images.
  function featureImages(id) {
    const curated = [...(articlesById.get(id)?.images || []), ...(curatedById.get(id) || [])];
    const seen = new Set(curated.map((image) => observationNumber(image.observation_id)).filter(Boolean));
    const matches = [];
    for (const image of locationsById.get(id) || []) {
      const number = observationNumber(image.observation_id);
      if (number && seen.has(number)) continue;
      if (number) seen.add(number);
      matches.push(image);
    }
    return [...curated, ...matches];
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
    const citation = image.source_url ? node('a', 'source-link', 'Image source and context') : sourceLink(image.source_id, 'Image source and context');
    if (image.source_url) {
      citation.href = image.source_url;
      citation.title = image.source_title;
      citation.target = '_blank';
      citation.rel = 'noopener noreferrer';
    }
    body.append(dl, node('p', '', image.view_note), citation);
    if (image.match_method) body.append(node('p', 'match-method', 'Location match · ' + image.match_method));
    if (image.observation_url) {
      const observation = node('a', 'source-link observation-link', 'Capture date · LROC observation record');
      observation.href = image.observation_url;
      observation.target = '_blank';
      observation.rel = 'noopener noreferrer';
      body.append(observation);
    }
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
    const images = featureImages(feature.iau_id);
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
    media.append(node('p', 'media-intro', 'Curated views and location-matched LROC observations. A location match means the IAU centre lies inside the image footprint; it is not an editorially selected portrait. Capture dates and published credits are linked.'));
    if (images.length) {
      const cards = node('div', 'media-cards');
      for (const image of images) cards.append(imageCard(image));
      media.append(cards);
    } else {
      media.append(node('p', 'no-images', 'No image with a verified capture date and credit has been added for this feature yet.'));
    }
    const archives = node('div', 'archive-links');
    archives.append(node('h4', '', 'Explore mission archives'));
    for (const [label, url] of [
      ['Search LROC gallery', 'https://lroc.im-ldi.com/images?query=' + encodeURIComponent(feature.name)],
      ['Chinese lunar data map', 'https://moon.bao.ac.cn/Moon/index/index.html'],
      ['Russian lunar mission pages', 'https://iki.cosmos.ru/tag/luna'],
    ]) {
      const link = node('a', 'source-link', label);
      link.href = url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      archives.append(link);
    }
    archives.append(node('p', '', 'Archive searches may contain additional images that have not yet been matched and checked for this feature.'));
    media.append(archives);
    grid.append(media);
    main.replaceChildren(top, catalogueFacts(feature), grid, node('p', 'data-note', 'Catalogue facts come from the IAU/USGS source snapshot. Research claims have their own source links. Image credits are the source’s published attribution; they do not establish legal ownership.'));
    document.title = feature.name + ' · LunarAtlas knowledge';
  }

  function searchText(feature, article, images) {
    return [feature.name, feature.feature_type, feature.naming_origin,
      ...(article ? Object.values(article.sections).flat().map((item) => item.text) : []),
      ...images.map((item) => item.title + ' ' + item.mission)].join(' ').toLocaleLowerCase();
  }

  function filteredFeatures() {
    const query = $('#search').value.trim().toLocaleLowerCase();
    const withImages = $('#has-images').checked;
    const articlesOnly = $('#articles-only').checked;
    return indexed.filter((item) => (!query || item.search.includes(query)) &&
      (!articlesOnly || item.article) && (!withImages || item.images.length));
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
    for (const { feature, article, images } of features.slice(0, visibleLimit)) {
      const button = node('button', 'feature-button');
      button.type = 'button';
      button.setAttribute('aria-current', String(feature.iau_id === selectedId));
      const label = node('span');
      label.append(node('span', 'feature-name', feature.name));
      label.append(node('small', '', article ? 'Research article' + (images.length ? ' · ' + images.length + ' mission views' : '') : feature.feature_type + (images.length ? ' · ' + images.length + ' mission views' : '')));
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
  Promise.all([load('/feature_articles.json'), load('/catalogue.json'), load('/mission_images.json'), load('/lroc_footprint_images.json'), load('/lroc_nac_images.json')])
    .then(([articles, fullCatalogue, missionImages, footprintImages, nacImages]) => {
      data = articles;
      catalogue = fullCatalogue;
      catalogueById = new Map(catalogue.features.map((feature) => [feature.iau_id, feature]));
      articlesById = new Map(data.features.map((article) => [article.iau_id, article]));
      const byId = (collections) => {
        const out = new Map();
        for (const collection of collections) {
          for (const feature of collection.features) out.set(feature.iau_id, [...(out.get(feature.iau_id) || []), ...feature.images]);
        }
        return out;
      };
      curatedById = byId([missionImages]);
      locationsById = byId([footprintImages, nacImages]);
      indexed = catalogue.features.map((feature) => {
        const article = articlesById.get(feature.iau_id);
        const images = featureImages(feature.iau_id);
        return { feature, article, images, search: searchText(feature, article, images) };
      }).sort((a, b) => Number(Boolean(b.article)) - Number(Boolean(a.article)) || a.feature.name.localeCompare(b.feature.name));
      const imaged = indexed.filter((item) => item.images.length);
      const curatedCount = data.features.reduce((sum, item) => sum + item.images.length, 0) + missionImages.features.reduce((sum, item) => sum + item.images.length, 0);
      const footprintCount = indexed.reduce((sum, item) => sum + item.images.filter((image) => image.match_method).length, 0);
      $('#coverage-count').textContent = data.features.length + ' articles · ' + curatedCount + ' curated images · ' + footprintCount + ' LROC location matches · ' + imaged.length + ' features with imagery';
      $('#articles-filter-label').textContent = 'Researched articles (' + data.features.length + ')';
      $('#images-filter-label').textContent = 'Mission images (' + imaged.length + ')';
      selectFromHash();
    })
    .catch((error) => { $('#detail').replaceChildren(node('p', 'error', 'Could not load the feature database: ' + error.message)); $('#result-count').textContent = 'Unavailable'; });
})();

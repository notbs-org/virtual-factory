FROM node:24-alpine@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5 AS core
WORKDIR /oip
ADD https://github.com/Open-Industry-Project/Open-Industry-Project.git#70d2886f69573cc43e75b24c822a71fade9687b8 /oip
RUN npm ci --ignore-scripts --no-fund --no-audit && npm cache clean --force

FROM node:24-alpine@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5 AS graphics
ADD --checksum=sha256:6a831e501974e52888e996ef7f02dd6e4d964e469717f3171249a14049d8b8d9 https://registry.npmjs.org/three/-/three-0.188.0.tgz /three.tgz
RUN tar xzf /three.tgz package/LICENSE package/build/three.module.js package/build/three.core.js \
    package/examples/jsm/controls/OrbitControls.js package/examples/jsm/loaders/GLTFLoader.js \
    package/examples/jsm/utils/BufferGeometryUtils.js package/examples/jsm/utils/SkeletonUtils.js

FROM core
RUN apk add --no-cache python3 py3-pip && python3 -m venv /venv
ENV PATH="/venv/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /factory
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=graphics /package /three
ADD --checksum=sha256:dadbb8c0835ad2fe78d7d06185bea2b498a796ae2e12ef51afc6551b403941ab https://raw.githubusercontent.com/notbs-org/.github/d80a8640fce71ab2bfe92b469b6a2c8fe22e1ed5/brand/svg/lockup-dark.svg /factory/brand.svg
ADD --checksum=sha256:64878eb73c9e9278d19ee414c59ab6ca18b626a01f4f68d70a9cc065430c3e34 https://raw.githubusercontent.com/notbs-org/.github/d80a8640fce71ab2bfe92b469b6a2c8fe22e1ed5/brand/web/favicon.svg /factory/favicon.svg
COPY LICENSE bridge.py ./
COPY line ./line
COPY live ./live
RUN chmod -R a+rX /factory
USER node
CMD ["python", "-m", "live.server"]

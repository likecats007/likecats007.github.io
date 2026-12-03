---
title: "EIP-721(ERC-721): 고유한 자산의 소유권을 기록하는 NFT 표준"
description: >-
  ERC-20과 ERC-721의 차이, tokenId와 안전한 전송 방식, CryptoKitties 메인넷 사례 및 NFT 메타데이터의 한계를
  살펴본다.
pubDate: 2026-12-03T13:08
category: 블로그/기술문서
tags:
  - Ethereum
  - EIP-721
  - ERC-721
  - NFT
  - 스마트컨트랙트
draft: false
---
NFT를 설명할 때 흔히 “대체 불가능한 토큰”이라고 한다. 여기서 중요한 점은 단지 이미지가 희귀하다는 것이 아니라, 컨트랙트가 각 자산의 식별자와 소유자를 개별적으로 추적한다는 점이다. EIP-721은 지갑과 마켓플레이스가 서로 다른 NFT 컨트랙트를 비슷한 방식으로 다룰 수 있게 인터페이스를 정리한다.

## 왜 EIP-721이 나왔나

ERC-20은 같은 컨트랙트 안의 토큰을 대체 가능한 수량으로 다룬다. 예를 들어 같은 토큰 1개와 다른 토큰 1개는 수량상 같은 단위다. 반면 각각의 고양이, 카드, 도메인 이름처럼 개체별 속성이 있는 자산은 소유권을 하나씩 구분해야 한다.

EIP-721은 각 자산에 고유한 `tokenId`를 두고, 그 ID마다 소유권과 승인 상태를 관리한다. 명세는 ERC-20 인터페이스만으로는 고유 자산을 추적하기 어렵다는 점을 출발점으로 삼는다. [EIP-721 공식 명세](https://eips.ethereum.org/EIPS/eip-721)

## 핵심 인터페이스

- `ownerOf(tokenId)`: 특정 NFT의 현재 소유자를 조회한다.
- `balanceOf(owner)`: 주소가 보유한 NFT 개수를 조회한다.
- `transferFrom(from, to, tokenId)`: 소유권을 이전한다.
- `safeTransferFrom(from, to, tokenId)`: 수신 컨트랙트가 NFT를 받을 수 있는지 확인하며 이전한다.
- `approve(to, tokenId)`: 특정 NFT 하나를 대신 옮길 주소를 승인한다.
- `setApprovalForAll(operator, approved)`: 운영자에게 해당 컬렉션의 전체 NFT 관리를 허용하거나 취소한다.

각 NFT의 생성·이전·소각은 `Transfer` 이벤트로 표현된다. `name`, `symbol`, `tokenURI` 같은 메타데이터 인터페이스는 선택 확장이므로 구현마다 지원 여부가 다를 수 있다. ERC-721은 ERC-165의 인터페이스 탐색도 사용해 컨트랙트가 특정 인터페이스를 지원하는지 확인하도록 설계되었다.

`safeTransferFrom`은 받는 쪽이 컨트랙트일 때 ERC-721 수신 훅을 호출한다. 훅을 구현하지 않았거나 예상한 값을 반환하지 않으면 전송을 되돌린다. 이는 NFT를 받을 줄 모르는 컨트랙트로 보내 자산을 꺼내지 못하게 되는 사고를 줄인다. 반대로 `transferFrom`에는 같은 수신 확인이 없으므로 컨트랙트 주소로 전송할 때 주의해야 한다.

## 실제 사용 사례: CryptoKitties

CryptoKitties는 EIP-721의 구현 사례로 표준 문서에 소개되어 있으며, 이더리움 메인넷의 컨트랙트도 공개되어 있다. 각 고양이는 서로 다른 ID로 식별되고, 컨트랙트는 그 ID의 소유자를 추적한다. 이를 통해 지갑이나 거래 서비스는 각 수집품을 개별 자산으로 표시하고 이전할 수 있다. [CryptoKitties 메인넷 컨트랙트](https://etherscan.io/address/0x06012c8cf97bead5deae237070f9587f8e7a266d), [EIP-721 구현 사례 목록](https://eips.ethereum.org/EIPS/eip-721#implementations)

## NFT를 볼 때 확인할 점

컨트랙트가 온체인에 기록하는 것은 tokenId와 소유권일 수 있지만, 이미지·설명 같은 메타데이터는 `tokenURI`가 가리키는 외부 서버나 분산 스토리지에 있을 수 있다. NFT를 보유한다고 해서 연결된 이미지의 저작권을 자동으로 얻거나 외부 서비스가 영구히 유지되는 것은 아니다. 컨트랙트의 메타데이터가 변경 가능한지도 따로 확인할 필요가 있다.

또 `setApprovalForAll`은 하나의 NFT가 아니라 컬렉션 전체를 대상으로 하는 넓은 권한이다. 마켓플레이스나 게임에 승인할 때에는 공식 주소인지 확인하고, 더 이상 사용하지 않는 승인은 해제하는 것이 좋다.

## 정리

ERC-721은 NFT를 “이미지 파일”이 아니라 **고유 ID를 가진 온체인 소유권 레코드**로 다루게 한다. 공통 인터페이스 덕분에 여러 앱이 같은 방식으로 NFT를 조회하고 이전할 수 있다. 하지만 표준은 메타데이터의 영속성이나 저작권, 프로젝트의 신뢰성을 보증하지 않는다. 실제 NFT를 평가할 때는 토큰 인터페이스와 함께 메타데이터 저장 위치 및 승인 권한을 확인해야 한다.

## 참고 자료

- [EIP-721: Non-Fungible Token Standard](https://eips.ethereum.org/EIPS/eip-721)
- [CryptoKitties contract on Etherscan](https://etherscan.io/address/0x06012c8cf97bead5deae237070f9587f8e7a266d)
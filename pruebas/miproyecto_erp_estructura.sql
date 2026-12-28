/*M!999999\- enable the sandbox mode */ 
-- MariaDB dump 10.19  Distrib 10.11.16-MariaDB, for Win64 (AMD64)
--
-- Host: 127.0.0.1    Database: miproyecto_erp
-- ------------------------------------------------------
-- Server version	10.11.16-MariaDB

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

--
-- Table structure for table `accounting_account`
--

DROP TABLE IF EXISTS `accounting_account`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounting_account` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `code` varchar(20) NOT NULL,
  `name` varchar(180) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `account_type` varchar(20) NOT NULL,
  `description` longtext NOT NULL,
  `is_group` tinyint(1) NOT NULL,
  `parent_id` bigint(20) DEFAULT NULL,
  `normal_balance` varchar(10) NOT NULL,
  `source_chart_account_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_account_company_code` (`company_id`,`code`),
  KEY `accounting_account_parent_id_b1e41435_fk_accounting_account_id` (`parent_id`),
  KEY `accounting_account_source_chart_account_1cc4d737_fk_accountin` (`source_chart_account_id`),
  CONSTRAINT `accounting_account_company_id_6ef40338_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `accounting_account_parent_id_b1e41435_fk_accounting_account_id` FOREIGN KEY (`parent_id`) REFERENCES `accounting_account` (`id`),
  CONSTRAINT `accounting_account_source_chart_account_1cc4d737_fk_accountin` FOREIGN KEY (`source_chart_account_id`) REFERENCES `accounting_chartofaccountsaccount` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=898 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounting_accountingsequence`
--

DROP TABLE IF EXISTS `accounting_accountingsequence`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounting_accountingsequence` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `year` smallint(5) unsigned NOT NULL CHECK (`year` >= 0),
  `prefix` varchar(30) NOT NULL,
  `next_number` bigint(20) unsigned NOT NULL CHECK (`next_number` >= 0),
  `padding` smallint(5) unsigned NOT NULL CHECK (`padding` >= 0),
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `journal_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_accounting_sequence_company_journal_year` (`company_id`,`journal_id`,`year`),
  KEY `accounting_accountin_journal_id_6f2021ff_fk_accountin` (`journal_id`),
  CONSTRAINT `accounting_accountin_company_id_730c8fb5_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `accounting_accountin_journal_id_6f2021ff_fk_accountin` FOREIGN KEY (`journal_id`) REFERENCES `accounting_journal` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=8 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounting_chartofaccounts`
--

DROP TABLE IF EXISTS `accounting_chartofaccounts`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounting_chartofaccounts` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `code` varchar(40) NOT NULL,
  `name` varchar(180) NOT NULL,
  `country` varchar(2) NOT NULL,
  `version` varchar(30) NOT NULL,
  `description` longtext NOT NULL,
  `is_default` tinyint(1) NOT NULL,
  `active` tinyint(1) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounting_chartofaccountsaccount`
--

DROP TABLE IF EXISTS `accounting_chartofaccountsaccount`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounting_chartofaccountsaccount` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `code` varchar(20) NOT NULL,
  `name` varchar(180) NOT NULL,
  `description` longtext NOT NULL,
  `account_type` varchar(20) NOT NULL,
  `is_group` tinyint(1) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `sort_order` int(10) unsigned NOT NULL CHECK (`sort_order` >= 0),
  `chart_id` bigint(20) NOT NULL,
  `parent_id` bigint(20) DEFAULT NULL,
  `normal_balance` varchar(10) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_chart_account_code` (`chart_id`,`code`),
  KEY `accounting_chartofac_parent_id_5f997a5d_fk_accountin` (`parent_id`),
  CONSTRAINT `accounting_chartofac_chart_id_05d6269c_fk_accountin` FOREIGN KEY (`chart_id`) REFERENCES `accounting_chartofaccounts` (`id`),
  CONSTRAINT `accounting_chartofac_parent_id_5f997a5d_fk_accountin` FOREIGN KEY (`parent_id`) REFERENCES `accounting_chartofaccountsaccount` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=898 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounting_journal`
--

DROP TABLE IF EXISTS `accounting_journal`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounting_journal` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `code` varchar(20) NOT NULL,
  `name` varchar(120) NOT NULL,
  `journal_type` varchar(20) NOT NULL,
  `description` longtext NOT NULL,
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_journal_company_code` (`company_id`,`code`),
  CONSTRAINT `accounting_journal_company_id_0acad163_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=8 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounting_journalentry`
--

DROP TABLE IF EXISTS `accounting_journalentry`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounting_journalentry` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `number` varchar(40) NOT NULL,
  `journal` varchar(20) NOT NULL,
  `entry_date` date NOT NULL,
  `description` varchar(255) NOT NULL,
  `source_type` varchar(40) NOT NULL,
  `source_id` bigint(20) unsigned DEFAULT NULL CHECK (`source_id` >= 0),
  `posted` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `external_reference` varchar(100) NOT NULL,
  `total_credit` decimal(14,2) NOT NULL,
  `total_debit` decimal(14,2) NOT NULL,
  `journal_record_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_journal_company_number` (`company_id`,`number`),
  UNIQUE KEY `uq_entry_company_source` (`company_id`,`source_type`,`source_id`),
  KEY `accounting_journalen_journal_record_id_7d7ccbe4_fk_accountin` (`journal_record_id`),
  CONSTRAINT `accounting_journalen_company_id_9e360981_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `accounting_journalen_journal_record_id_7d7ccbe4_fk_accountin` FOREIGN KEY (`journal_record_id`) REFERENCES `accounting_journal` (`id`),
  CONSTRAINT `ck_entry_debit_nonnegative` CHECK (`total_debit` >= 0),
  CONSTRAINT `ck_entry_credit_nonnegative` CHECK (`total_credit` >= 0)
) ENGINE=InnoDB AUTO_INCREMENT=23 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounting_journalline`
--

DROP TABLE IF EXISTS `accounting_journalline`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounting_journalline` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `description` varchar(255) NOT NULL,
  `debit` decimal(14,2) NOT NULL,
  `credit` decimal(14,2) NOT NULL,
  `account_id` bigint(20) NOT NULL,
  `entry_id` bigint(20) NOT NULL,
  `position` int(10) unsigned NOT NULL CHECK (`position` >= 0),
  `contact_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `accounting_journalli_account_id_2355bfed_fk_accountin` (`account_id`),
  KEY `accounting_journalli_entry_id_a1a8fdef_fk_accountin` (`entry_id`),
  KEY `accounting_journalli_contact_id_4be4ea73_fk_contacts_` (`contact_id`),
  CONSTRAINT `accounting_journalli_account_id_2355bfed_fk_accountin` FOREIGN KEY (`account_id`) REFERENCES `accounting_account` (`id`),
  CONSTRAINT `accounting_journalli_contact_id_4be4ea73_fk_contacts_` FOREIGN KEY (`contact_id`) REFERENCES `contacts_contact` (`id`),
  CONSTRAINT `accounting_journalli_entry_id_a1a8fdef_fk_accountin` FOREIGN KEY (`entry_id`) REFERENCES `accounting_journalentry` (`id`),
  CONSTRAINT `ck_line_debit_nonnegative` CHECK (`debit` >= 0),
  CONSTRAINT `ck_line_credit_nonnegative` CHECK (`credit` >= 0),
  CONSTRAINT `ck_line_one_side_only` CHECK (`debit` <= 0 or `credit` <= 0)
) ENGINE=InnoDB AUTO_INCREMENT=60 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_company`
--

DROP TABLE IF EXISTS `accounts_company`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_company` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `name` varchar(180) NOT NULL,
  `legal_name` varchar(220) NOT NULL,
  `tax_id` varchar(40) NOT NULL,
  `address` varchar(255) NOT NULL,
  `postal_code` varchar(15) NOT NULL,
  `city` varchar(100) NOT NULL,
  `province` varchar(100) NOT NULL,
  `country` varchar(2) NOT NULL,
  `email` varchar(254) NOT NULL,
  `phone` varchar(40) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `currency` varchar(3) NOT NULL,
  `fiscal_year_start_month` smallint(5) unsigned NOT NULL CHECK (`fiscal_year_start_month` >= 0),
  `language` varchar(5) NOT NULL,
  `logo` varchar(100) DEFAULT NULL,
  `timezone` varchar(50) NOT NULL,
  `website` varchar(200) NOT NULL,
  `chart_of_accounts_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `accounts_company_chart_of_accounts_id_7f454e08_fk_accountin` (`chart_of_accounts_id`),
  CONSTRAINT `accounts_company_chart_of_accounts_id_7f454e08_fk_accountin` FOREIGN KEY (`chart_of_accounts_id`) REFERENCES `accounting_chartofaccounts` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=6 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_companygroup`
--

DROP TABLE IF EXISTS `accounts_companygroup`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_companygroup` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `name` varchar(100) NOT NULL,
  `code` varchar(100) NOT NULL,
  `description` longtext NOT NULL,
  `is_system` tinyint(1) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_company_group_name` (`company_id`,`name`),
  UNIQUE KEY `uq_company_group_code` (`company_id`,`code`),
  KEY `accounts_companygroup_code_d3051343` (`code`),
  CONSTRAINT `accounts_companygroup_company_id_47bcc92c_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=11 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_companygrouppermission`
--

DROP TABLE IF EXISTS `accounts_companygrouppermission`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_companygrouppermission` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `permission_code` varchar(100) NOT NULL,
  `group_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_company_group_permission` (`group_id`,`permission_code`),
  KEY `idx_group_permission_code` (`permission_code`),
  CONSTRAINT `accounts_companygrou_group_id_9a17093c_fk_accounts_` FOREIGN KEY (`group_id`) REFERENCES `accounts_companygroup` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=67 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_companymembership`
--

DROP TABLE IF EXISTS `accounts_companymembership`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_companymembership` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `role` varchar(20) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `permissions` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`permissions`)),
  `company_id` bigint(20) NOT NULL,
  `user_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_user_company_membership` (`user_id`,`company_id`),
  KEY `accounts_companymemb_company_id_45c6d3dd_fk_accounts_` (`company_id`),
  CONSTRAINT `accounts_companymemb_company_id_45c6d3dd_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `accounts_companymembership_user_id_c7315433_fk_accounts_user_id` FOREIGN KEY (`user_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_companymembershipgroup`
--

DROP TABLE IF EXISTS `accounts_companymembershipgroup`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_companymembershipgroup` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `group_id` bigint(20) NOT NULL,
  `membership_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_membership_company_group` (`membership_id`,`group_id`),
  KEY `accounts_companymemb_group_id_5893622d_fk_accounts_` (`group_id`),
  CONSTRAINT `accounts_companymemb_group_id_5893622d_fk_accounts_` FOREIGN KEY (`group_id`) REFERENCES `accounts_companygroup` (`id`),
  CONSTRAINT `accounts_companymemb_membership_id_fffd489a_fk_accounts_` FOREIGN KEY (`membership_id`) REFERENCES `accounts_companymembership` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_companysetting`
--

DROP TABLE IF EXISTS `accounts_companysetting`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_companysetting` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `theme` varchar(20) NOT NULL,
  `palette` varchar(40) NOT NULL,
  `primary_color` varchar(7) NOT NULL,
  `primary_hover_color` varchar(7) NOT NULL,
  `sidebar_color` varchar(7) NOT NULL,
  `sidebar_hover_color` varchar(7) NOT NULL,
  `background_color` varchar(7) NOT NULL,
  `surface_color` varchar(7) NOT NULL,
  `text_color` varchar(7) NOT NULL,
  `muted_color` varchar(7) NOT NULL,
  `border_color` varchar(7) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `company_id` (`company_id`),
  CONSTRAINT `accounts_companysett_company_id_93b1f1e6_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_documentsequence`
--

DROP TABLE IF EXISTS `accounts_documentsequence`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_documentsequence` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `document_type` varchar(30) NOT NULL,
  `prefix` varchar(20) NOT NULL,
  `next_number` bigint(20) unsigned NOT NULL CHECK (`next_number` >= 0),
  `padding` smallint(5) unsigned NOT NULL CHECK (`padding` >= 0),
  `reset_yearly` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `year` smallint(5) unsigned NOT NULL CHECK (`year` >= 0),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_company_document_sequence` (`company_id`,`document_type`,`year`),
  KEY `accounts_documentsequence_company_id_491a4aa7` (`company_id`),
  CONSTRAINT `accounts_documentseq_company_id_491a4aa7_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=9 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_user`
--

DROP TABLE IF EXISTS `accounts_user`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_user` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `password` varchar(128) NOT NULL,
  `last_login` datetime(6) DEFAULT NULL,
  `is_superuser` tinyint(1) NOT NULL,
  `username` varchar(150) NOT NULL,
  `first_name` varchar(150) NOT NULL,
  `last_name` varchar(150) NOT NULL,
  `email` varchar(254) NOT NULL,
  `is_staff` tinyint(1) NOT NULL,
  `is_active` tinyint(1) NOT NULL,
  `date_joined` datetime(6) NOT NULL,
  `is_general_admin` tinyint(1) NOT NULL,
  `active` tinyint(1) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `username` (`username`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_user_groups`
--

DROP TABLE IF EXISTS `accounts_user_groups`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_user_groups` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `user_id` bigint(20) NOT NULL,
  `group_id` int(11) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `accounts_user_groups_user_id_group_id_59c0b32f_uniq` (`user_id`,`group_id`),
  KEY `accounts_user_groups_group_id_bd11a704_fk_auth_group_id` (`group_id`),
  CONSTRAINT `accounts_user_groups_group_id_bd11a704_fk_auth_group_id` FOREIGN KEY (`group_id`) REFERENCES `auth_group` (`id`),
  CONSTRAINT `accounts_user_groups_user_id_52b62117_fk_accounts_user_id` FOREIGN KEY (`user_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `accounts_user_user_permissions`
--

DROP TABLE IF EXISTS `accounts_user_user_permissions`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_user_user_permissions` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `user_id` bigint(20) NOT NULL,
  `permission_id` int(11) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `accounts_user_user_permi_user_id_permission_id_2ab516c2_uniq` (`user_id`,`permission_id`),
  KEY `accounts_user_user_p_permission_id_113bb443_fk_auth_perm` (`permission_id`),
  CONSTRAINT `accounts_user_user_p_permission_id_113bb443_fk_auth_perm` FOREIGN KEY (`permission_id`) REFERENCES `auth_permission` (`id`),
  CONSTRAINT `accounts_user_user_p_user_id_e4f0a161_fk_accounts_` FOREIGN KEY (`user_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `auth_group`
--

DROP TABLE IF EXISTS `auth_group`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `auth_group` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `name` varchar(150) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `auth_group_permissions`
--

DROP TABLE IF EXISTS `auth_group_permissions`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `auth_group_permissions` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `group_id` int(11) NOT NULL,
  `permission_id` int(11) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `auth_group_permissions_group_id_permission_id_0cd325b0_uniq` (`group_id`,`permission_id`),
  KEY `auth_group_permissio_permission_id_84c5c92e_fk_auth_perm` (`permission_id`),
  CONSTRAINT `auth_group_permissio_permission_id_84c5c92e_fk_auth_perm` FOREIGN KEY (`permission_id`) REFERENCES `auth_permission` (`id`),
  CONSTRAINT `auth_group_permissions_group_id_b120cbf9_fk_auth_group_id` FOREIGN KEY (`group_id`) REFERENCES `auth_group` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `auth_permission`
--

DROP TABLE IF EXISTS `auth_permission`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `auth_permission` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `content_type_id` int(11) NOT NULL,
  `codename` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `auth_permission_content_type_id_codename_01ab375a_uniq` (`content_type_id`,`codename`),
  CONSTRAINT `auth_permission_content_type_id_2f476e4b_fk_django_co` FOREIGN KEY (`content_type_id`) REFERENCES `django_content_type` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=169 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `catalog_product`
--

DROP TABLE IF EXISTS `catalog_product`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `catalog_product` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `sku` varchar(60) NOT NULL,
  `name` varchar(200) NOT NULL,
  `description` longtext NOT NULL,
  `unit` varchar(20) NOT NULL,
  `purchase_price` decimal(14,4) NOT NULL,
  `sale_price` decimal(14,4) NOT NULL,
  `vat_rate` decimal(5,2) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `barcode` varchar(60) DEFAULT NULL,
  `category` varchar(100) NOT NULL,
  `discount_percent` decimal(5,2) NOT NULL,
  `height` decimal(12,2) DEFAULT NULL,
  `length` decimal(12,2) DEFAULT NULL,
  `manage_stock` tinyint(1) NOT NULL,
  `manufacturer` varchar(120) NOT NULL,
  `maximum_stock` decimal(14,3) DEFAULT NULL,
  `minimum_stock` decimal(14,3) NOT NULL,
  `purchase_vat_rate` decimal(5,2) NOT NULL,
  `sale_vat_rate` decimal(5,2) NOT NULL,
  `stock` decimal(14,3) NOT NULL,
  `weight` decimal(12,3) DEFAULT NULL,
  `width` decimal(12,2) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_product_company_sku` (`company_id`,`sku`),
  UNIQUE KEY `uq_product_company_barcode` (`company_id`,`barcode`),
  CONSTRAINT `catalog_product_company_id_ec113db9_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `contacts_contact`
--

DROP TABLE IF EXISTS `contacts_contact`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `contacts_contact` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `code` varchar(40) NOT NULL,
  `contact_type` varchar(20) NOT NULL,
  `name` varchar(200) NOT NULL,
  `legal_name` varchar(220) NOT NULL,
  `tax_id` varchar(40) NOT NULL,
  `email` varchar(254) NOT NULL,
  `phone` varchar(40) NOT NULL,
  `address` varchar(255) NOT NULL,
  `city` varchar(100) NOT NULL,
  `postal_code` varchar(15) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `notes` longtext NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `bank_name` varchar(120) NOT NULL,
  `billing_address` varchar(255) NOT NULL,
  `billing_city` varchar(100) NOT NULL,
  `billing_country` varchar(2) NOT NULL,
  `billing_postal_code` varchar(15) NOT NULL,
  `billing_province` varchar(100) NOT NULL,
  `contact_person` varchar(150) NOT NULL,
  `country` varchar(2) NOT NULL,
  `credit_limit` decimal(14,2) NOT NULL,
  `discount_percent` decimal(5,2) NOT NULL,
  `fax` varchar(40) NOT NULL,
  `iban` varchar(34) NOT NULL,
  `mobile` varchar(40) NOT NULL,
  `payment_method` varchar(20) NOT NULL,
  `payment_term_days` smallint(5) unsigned NOT NULL CHECK (`payment_term_days` >= 0),
  `province` varchar(100) NOT NULL,
  `shipping_address` varchar(255) NOT NULL,
  `shipping_city` varchar(100) NOT NULL,
  `shipping_country` varchar(2) NOT NULL,
  `shipping_postal_code` varchar(15) NOT NULL,
  `shipping_province` varchar(100) NOT NULL,
  `swift` varchar(11) NOT NULL,
  `website` varchar(200) NOT NULL,
  `business_activity` varchar(200) NOT NULL,
  `entity_type` varchar(20) NOT NULL,
  `trade_name` varchar(200) NOT NULL,
  `payment_term_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_contact_company_code` (`company_id`,`code`),
  KEY `contacts_contact_payment_term_id_2ae35861_fk_contacts_` (`payment_term_id`),
  CONSTRAINT `contacts_contact_company_id_537aca39_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `contacts_contact_payment_term_id_2ae35861_fk_contacts_` FOREIGN KEY (`payment_term_id`) REFERENCES `contacts_paymentterm` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=15 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `contacts_contactperson`
--

DROP TABLE IF EXISTS `contacts_contactperson`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `contacts_contactperson` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `name` varchar(150) NOT NULL,
  `position` varchar(120) NOT NULL,
  `department` varchar(120) NOT NULL,
  `email` varchar(254) NOT NULL,
  `phone` varchar(40) NOT NULL,
  `mobile` varchar(40) NOT NULL,
  `functions` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`functions`)),
  `is_primary` tinyint(1) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `notes` longtext NOT NULL,
  `contact_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `contacts_contactpers_contact_id_d552705d_fk_contacts_` (`contact_id`),
  CONSTRAINT `contacts_contactpers_contact_id_d552705d_fk_contacts_` FOREIGN KEY (`contact_id`) REFERENCES `contacts_contact` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `contacts_paymentterm`
--

DROP TABLE IF EXISTS `contacts_paymentterm`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `contacts_paymentterm` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `name` varchar(120) NOT NULL,
  `description` longtext NOT NULL,
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_payment_term_company_name` (`company_id`,`name`),
  CONSTRAINT `contacts_paymentterm_company_id_491d24fd_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `contacts_paymenttermline`
--

DROP TABLE IF EXISTS `contacts_paymenttermline`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `contacts_paymenttermline` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `sequence` smallint(5) unsigned NOT NULL CHECK (`sequence` >= 0),
  `calculation_type` varchar(20) NOT NULL,
  `days_after` smallint(5) unsigned DEFAULT NULL CHECK (`days_after` >= 0),
  `fixed_day` smallint(5) unsigned DEFAULT NULL CHECK (`fixed_day` >= 0),
  `percentage` decimal(5,2) DEFAULT NULL,
  `fixed_amount` decimal(14,2) DEFAULT NULL,
  `payment_term_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_payment_term_line_sequence` (`payment_term_id`,`sequence`),
  CONSTRAINT `contacts_paymentterm_payment_term_id_97fd2ea2_fk_contacts_` FOREIGN KEY (`payment_term_id`) REFERENCES `contacts_paymentterm` (`id`),
  CONSTRAINT `ck_payment_term_line_one_amount` CHECK (`fixed_amount` is null and `percentage` is not null or `fixed_amount` is not null and `percentage` is null)
) ENGINE=InnoDB AUTO_INCREMENT=4 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `core_installationconfig`
--

DROP TABLE IF EXISTS `core_installationconfig`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `core_installationconfig` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `installation_name` varchar(180) NOT NULL,
  `country` varchar(2) NOT NULL,
  `currency` varchar(3) NOT NULL,
  `language` varchar(5) NOT NULL,
  `timezone` varchar(50) NOT NULL,
  `setup_completed` tinyint(1) NOT NULL,
  `setup_completed_at` datetime(6) DEFAULT NULL,
  `created_by_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `core_installationcon_created_by_id_faf3ad77_fk_accounts_` (`created_by_id`),
  CONSTRAINT `core_installationcon_created_by_id_faf3ad77_fk_accounts_` FOREIGN KEY (`created_by_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `django_admin_log`
--

DROP TABLE IF EXISTS `django_admin_log`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `django_admin_log` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `action_time` datetime(6) NOT NULL,
  `object_id` longtext DEFAULT NULL,
  `object_repr` varchar(200) NOT NULL,
  `action_flag` smallint(5) unsigned NOT NULL CHECK (`action_flag` >= 0),
  `change_message` longtext NOT NULL,
  `content_type_id` int(11) DEFAULT NULL,
  `user_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `django_admin_log_content_type_id_c4bce8eb_fk_django_co` (`content_type_id`),
  KEY `django_admin_log_user_id_c564eba6_fk_accounts_user_id` (`user_id`),
  CONSTRAINT `django_admin_log_content_type_id_c4bce8eb_fk_django_co` FOREIGN KEY (`content_type_id`) REFERENCES `django_content_type` (`id`),
  CONSTRAINT `django_admin_log_user_id_c564eba6_fk_accounts_user_id` FOREIGN KEY (`user_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=4 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `django_content_type`
--

DROP TABLE IF EXISTS `django_content_type`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `django_content_type` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `app_label` varchar(100) NOT NULL,
  `model` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `django_content_type_app_label_model_76bd3d3b_uniq` (`app_label`,`model`)
) ENGINE=InnoDB AUTO_INCREMENT=43 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `django_migrations`
--

DROP TABLE IF EXISTS `django_migrations`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `django_migrations` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `app` varchar(255) NOT NULL,
  `name` varchar(255) NOT NULL,
  `applied` datetime(6) NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=64 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `django_session`
--

DROP TABLE IF EXISTS `django_session`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `django_session` (
  `session_key` varchar(40) NOT NULL,
  `session_data` longtext NOT NULL,
  `expire_date` datetime(6) NOT NULL,
  PRIMARY KEY (`session_key`),
  KEY `django_session_expire_date_a5c62663` (`expire_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `documents_documenttemplate`
--

DROP TABLE IF EXISTS `documents_documenttemplate`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `documents_documenttemplate` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `name` varchar(120) NOT NULL,
  `document_type` varchar(30) NOT NULL,
  `is_default` tinyint(1) NOT NULL,
  `configuration` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`configuration`)),
  `footer_text` longtext NOT NULL,
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `description` longtext NOT NULL,
  PRIMARY KEY (`id`),
  KEY `documents_documentte_company_id_41755d70_fk_accounts_` (`company_id`),
  CONSTRAINT `documents_documentte_company_id_41755d70_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `purchases_purchasedocument`
--

DROP TABLE IF EXISTS `purchases_purchasedocument`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `purchases_purchasedocument` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `document_type` varchar(20) NOT NULL,
  `number` varchar(40) NOT NULL,
  `document_date` date NOT NULL,
  `due_date` date DEFAULT NULL,
  `status` varchar(20) NOT NULL,
  `net_total` decimal(14,2) NOT NULL,
  `tax_total` decimal(14,2) NOT NULL,
  `total` decimal(14,2) NOT NULL,
  `notes` longtext NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `supplier_id` bigint(20) NOT NULL,
  `contact_address` varchar(255) NOT NULL,
  `contact_city` varchar(100) NOT NULL,
  `contact_country` varchar(2) NOT NULL,
  `contact_email` varchar(254) NOT NULL,
  `contact_legal_name` varchar(220) NOT NULL,
  `contact_name` varchar(200) NOT NULL,
  `contact_phone` varchar(40) NOT NULL,
  `contact_postal_code` varchar(15) NOT NULL,
  `contact_province` varchar(100) NOT NULL,
  `contact_tax_id` varchar(40) NOT NULL,
  `discount_total` decimal(14,2) NOT NULL,
  `external_reference` varchar(100) NOT NULL,
  `payment_method` varchar(20) NOT NULL,
  `payment_term_days` smallint(5) unsigned NOT NULL CHECK (`payment_term_days` >= 0),
  `source_document_id` bigint(20) DEFAULT NULL,
  `contact_person_id` bigint(20) DEFAULT NULL,
  `contact_person_department` varchar(120) NOT NULL,
  `contact_person_email` varchar(254) NOT NULL,
  `contact_person_mobile` varchar(40) NOT NULL,
  `contact_person_name` varchar(150) NOT NULL,
  `contact_person_phone` varchar(40) NOT NULL,
  `contact_person_position` varchar(120) NOT NULL,
  `payment_term_id` bigint(20) DEFAULT NULL,
  `payment_term_name` varchar(120) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_purchase_doc_number` (`company_id`,`document_type`,`number`),
  KEY `purchases_purchasedo_supplier_id_81e931aa_fk_contacts_` (`supplier_id`),
  KEY `purchases_purchasedo_source_document_id_78cdd9e5_fk_purchases` (`source_document_id`),
  KEY `purchases_purchasedo_contact_person_id_0ed1fceb_fk_contacts_` (`contact_person_id`),
  KEY `purchases_purchasedo_payment_term_id_cf3fc35f_fk_contacts_` (`payment_term_id`),
  CONSTRAINT `purchases_purchasedo_company_id_17391795_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `purchases_purchasedo_contact_person_id_0ed1fceb_fk_contacts_` FOREIGN KEY (`contact_person_id`) REFERENCES `contacts_contactperson` (`id`),
  CONSTRAINT `purchases_purchasedo_payment_term_id_cf3fc35f_fk_contacts_` FOREIGN KEY (`payment_term_id`) REFERENCES `contacts_paymentterm` (`id`),
  CONSTRAINT `purchases_purchasedo_source_document_id_78cdd9e5_fk_purchases` FOREIGN KEY (`source_document_id`) REFERENCES `purchases_purchasedocument` (`id`),
  CONSTRAINT `purchases_purchasedo_supplier_id_81e931aa_fk_contacts_` FOREIGN KEY (`supplier_id`) REFERENCES `contacts_contact` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=16 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `purchases_purchaseduedate`
--

DROP TABLE IF EXISTS `purchases_purchaseduedate`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `purchases_purchaseduedate` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `installment_number` smallint(5) unsigned NOT NULL CHECK (`installment_number` >= 0),
  `due_date` date NOT NULL,
  `amount` decimal(14,2) NOT NULL,
  `amount_paid` decimal(14,2) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `invoice_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_purchase_due_installment` (`invoice_id`,`installment_number`),
  KEY `purchases_purchasedu_company_id_13574745_fk_accounts_` (`company_id`),
  CONSTRAINT `purchases_purchasedu_company_id_13574745_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `purchases_purchasedu_invoice_id_90285fd1_fk_purchases` FOREIGN KEY (`invoice_id`) REFERENCES `purchases_purchasedocument` (`id`),
  CONSTRAINT `ck_purchase_due_amount_positive` CHECK (`amount` > 0),
  CONSTRAINT `ck_purchase_due_paid_nonnegative` CHECK (`amount_paid` >= 0),
  CONSTRAINT `ck_purchase_due_paid_lte_amount` CHECK (`amount_paid` <= `amount`)
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `purchases_purchaseline`
--

DROP TABLE IF EXISTS `purchases_purchaseline`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `purchases_purchaseline` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `description` varchar(255) NOT NULL,
  `quantity` decimal(14,3) NOT NULL,
  `unit_price` decimal(14,4) NOT NULL,
  `vat_rate` decimal(5,2) NOT NULL,
  `line_total` decimal(14,2) NOT NULL,
  `document_id` bigint(20) NOT NULL,
  `product_id` bigint(20) DEFAULT NULL,
  `discount_amount` decimal(14,2) NOT NULL,
  `discount_percent` decimal(5,2) NOT NULL,
  `net_total` decimal(14,2) NOT NULL,
  `position` int(10) unsigned NOT NULL CHECK (`position` >= 0),
  `product_sku` varchar(60) NOT NULL,
  `tax_total` decimal(14,2) NOT NULL,
  `unit` varchar(20) NOT NULL,
  `source_line_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `purchases_purchaseli_document_id_1a3bca95_fk_purchases` (`document_id`),
  KEY `purchases_purchaseline_product_id_c3469adb_fk_catalog_product_id` (`product_id`),
  KEY `purchases_purchaseli_source_line_id_6b82b4bf_fk_purchases` (`source_line_id`),
  CONSTRAINT `purchases_purchaseli_document_id_1a3bca95_fk_purchases` FOREIGN KEY (`document_id`) REFERENCES `purchases_purchasedocument` (`id`),
  CONSTRAINT `purchases_purchaseli_source_line_id_6b82b4bf_fk_purchases` FOREIGN KEY (`source_line_id`) REFERENCES `purchases_purchaseline` (`id`),
  CONSTRAINT `purchases_purchaseline_product_id_c3469adb_fk_catalog_product_id` FOREIGN KEY (`product_id`) REFERENCES `catalog_product` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=12 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `sales_salesdocument`
--

DROP TABLE IF EXISTS `sales_salesdocument`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `sales_salesdocument` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `document_type` varchar(20) NOT NULL,
  `number` varchar(40) NOT NULL,
  `document_date` date NOT NULL,
  `due_date` date DEFAULT NULL,
  `status` varchar(20) NOT NULL,
  `net_total` decimal(14,2) NOT NULL,
  `tax_total` decimal(14,2) NOT NULL,
  `total` decimal(14,2) NOT NULL,
  `notes` longtext NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `customer_id` bigint(20) NOT NULL,
  `contact_address` varchar(255) NOT NULL,
  `contact_city` varchar(100) NOT NULL,
  `contact_country` varchar(2) NOT NULL,
  `contact_email` varchar(254) NOT NULL,
  `contact_legal_name` varchar(220) NOT NULL,
  `contact_name` varchar(200) NOT NULL,
  `contact_phone` varchar(40) NOT NULL,
  `contact_postal_code` varchar(15) NOT NULL,
  `contact_province` varchar(100) NOT NULL,
  `contact_tax_id` varchar(40) NOT NULL,
  `discount_total` decimal(14,2) NOT NULL,
  `external_reference` varchar(100) NOT NULL,
  `payment_method` varchar(20) NOT NULL,
  `payment_term_days` smallint(5) unsigned NOT NULL CHECK (`payment_term_days` >= 0),
  `source_document_id` bigint(20) DEFAULT NULL,
  `contact_person_id` bigint(20) DEFAULT NULL,
  `contact_person_department` varchar(120) NOT NULL,
  `contact_person_email` varchar(254) NOT NULL,
  `contact_person_mobile` varchar(40) NOT NULL,
  `contact_person_name` varchar(150) NOT NULL,
  `contact_person_phone` varchar(40) NOT NULL,
  `contact_person_position` varchar(120) NOT NULL,
  `payment_term_id` bigint(20) DEFAULT NULL,
  `payment_term_name` varchar(120) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_sales_doc_number` (`company_id`,`document_type`,`number`),
  KEY `sales_salesdocument_customer_id_566500df_fk_contacts_contact_id` (`customer_id`),
  KEY `sales_salesdocument_source_document_id_5fb54fde_fk_sales_sal` (`source_document_id`),
  KEY `sales_salesdocument_contact_person_id_1bbc6f32_fk_contacts_` (`contact_person_id`),
  KEY `sales_salesdocument_payment_term_id_19882553_fk_contacts_` (`payment_term_id`),
  CONSTRAINT `sales_salesdocument_company_id_356e721f_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `sales_salesdocument_contact_person_id_1bbc6f32_fk_contacts_` FOREIGN KEY (`contact_person_id`) REFERENCES `contacts_contactperson` (`id`),
  CONSTRAINT `sales_salesdocument_customer_id_566500df_fk_contacts_contact_id` FOREIGN KEY (`customer_id`) REFERENCES `contacts_contact` (`id`),
  CONSTRAINT `sales_salesdocument_payment_term_id_19882553_fk_contacts_` FOREIGN KEY (`payment_term_id`) REFERENCES `contacts_paymentterm` (`id`),
  CONSTRAINT `sales_salesdocument_source_document_id_5fb54fde_fk_sales_sal` FOREIGN KEY (`source_document_id`) REFERENCES `sales_salesdocument` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=39 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `sales_salesduedate`
--

DROP TABLE IF EXISTS `sales_salesduedate`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `sales_salesduedate` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `installment_number` smallint(5) unsigned NOT NULL CHECK (`installment_number` >= 0),
  `due_date` date NOT NULL,
  `amount` decimal(14,2) NOT NULL,
  `amount_paid` decimal(14,2) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `invoice_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_sales_due_installment` (`invoice_id`,`installment_number`),
  KEY `sales_salesduedate_company_id_c51bf416_fk_accounts_company_id` (`company_id`),
  CONSTRAINT `sales_salesduedate_company_id_c51bf416_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `sales_salesduedate_invoice_id_3eda0b9a_fk_sales_salesdocument_id` FOREIGN KEY (`invoice_id`) REFERENCES `sales_salesdocument` (`id`),
  CONSTRAINT `ck_sales_due_amount_positive` CHECK (`amount` > 0),
  CONSTRAINT `ck_sales_due_paid_nonnegative` CHECK (`amount_paid` >= 0),
  CONSTRAINT `ck_sales_due_paid_lte_amount` CHECK (`amount_paid` <= `amount`)
) ENGINE=InnoDB AUTO_INCREMENT=10 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `sales_salesline`
--

DROP TABLE IF EXISTS `sales_salesline`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `sales_salesline` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `description` varchar(255) NOT NULL,
  `quantity` decimal(14,3) NOT NULL,
  `unit_price` decimal(14,4) NOT NULL,
  `vat_rate` decimal(5,2) NOT NULL,
  `line_total` decimal(14,2) NOT NULL,
  `document_id` bigint(20) NOT NULL,
  `product_id` bigint(20) DEFAULT NULL,
  `discount_amount` decimal(14,2) NOT NULL,
  `discount_percent` decimal(5,2) NOT NULL,
  `net_total` decimal(14,2) NOT NULL,
  `position` int(10) unsigned NOT NULL CHECK (`position` >= 0),
  `product_sku` varchar(60) NOT NULL,
  `tax_total` decimal(14,2) NOT NULL,
  `unit` varchar(20) NOT NULL,
  `source_line_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `sales_salesline_document_id_7b9b410a_fk_sales_salesdocument_id` (`document_id`),
  KEY `sales_salesline_product_id_869587c1_fk_catalog_product_id` (`product_id`),
  KEY `sales_salesline_source_line_id_f4ed6211_fk_sales_salesline_id` (`source_line_id`),
  CONSTRAINT `sales_salesline_document_id_7b9b410a_fk_sales_salesdocument_id` FOREIGN KEY (`document_id`) REFERENCES `sales_salesdocument` (`id`),
  CONSTRAINT `sales_salesline_product_id_869587c1_fk_catalog_product_id` FOREIGN KEY (`product_id`) REFERENCES `catalog_product` (`id`),
  CONSTRAINT `sales_salesline_source_line_id_f4ed6211_fk_sales_salesline_id` FOREIGN KEY (`source_line_id`) REFERENCES `sales_salesline` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=45 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `sales_salespaymenttermchange`
--

DROP TABLE IF EXISTS `sales_salespaymenttermchange`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `sales_salespaymenttermchange` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `previous_payment_term_name` varchar(120) NOT NULL,
  `new_payment_term_name` varchar(120) NOT NULL,
  `reason` longtext NOT NULL,
  `changed_at` datetime(6) NOT NULL,
  `changed_by_id` bigint(20) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `document_id` bigint(20) NOT NULL,
  `new_payment_term_id` bigint(20) DEFAULT NULL,
  `previous_payment_term_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `sales_salespaymentte_changed_by_id_7f8829a8_fk_accounts_` (`changed_by_id`),
  KEY `sales_salespaymentte_company_id_e17df484_fk_accounts_` (`company_id`),
  KEY `sales_salespaymentte_document_id_feac0878_fk_sales_sal` (`document_id`),
  KEY `sales_salespaymentte_new_payment_term_id_587aa304_fk_contacts_` (`new_payment_term_id`),
  KEY `sales_salespaymentte_previous_payment_ter_ebe90691_fk_contacts_` (`previous_payment_term_id`),
  CONSTRAINT `sales_salespaymentte_changed_by_id_7f8829a8_fk_accounts_` FOREIGN KEY (`changed_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `sales_salespaymentte_company_id_e17df484_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `sales_salespaymentte_document_id_feac0878_fk_sales_sal` FOREIGN KEY (`document_id`) REFERENCES `sales_salesdocument` (`id`),
  CONSTRAINT `sales_salespaymentte_new_payment_term_id_587aa304_fk_contacts_` FOREIGN KEY (`new_payment_term_id`) REFERENCES `contacts_paymentterm` (`id`),
  CONSTRAINT `sales_salespaymentte_previous_payment_ter_ebe90691_fk_contacts_` FOREIGN KEY (`previous_payment_term_id`) REFERENCES `contacts_paymentterm` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `treasury_bankaccount`
--

DROP TABLE IF EXISTS `treasury_bankaccount`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treasury_bankaccount` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `name` varchar(120) NOT NULL,
  `bank_name` varchar(120) NOT NULL,
  `account_holder` varchar(180) NOT NULL,
  `iban` varchar(34) DEFAULT NULL,
  `bic` varchar(11) NOT NULL,
  `currency` varchar(3) NOT NULL,
  `is_default_for_receipts` tinyint(1) NOT NULL,
  `is_default_for_payments` tinyint(1) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `notes` longtext NOT NULL,
  `accounting_account_id` bigint(20) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `journal_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_bank_account_company_iban` (`company_id`,`iban`),
  KEY `treasury_bankaccount_accounting_account_i_b34fe1da_fk_accountin` (`accounting_account_id`),
  KEY `treasury_bankaccount_journal_id_591b582b_fk_accountin` (`journal_id`),
  KEY `idx_bank_company_active` (`company_id`,`active`),
  CONSTRAINT `treasury_bankaccount_accounting_account_i_b34fe1da_fk_accountin` FOREIGN KEY (`accounting_account_id`) REFERENCES `accounting_account` (`id`),
  CONSTRAINT `treasury_bankaccount_company_id_0fe84615_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `treasury_bankaccount_journal_id_591b582b_fk_accountin` FOREIGN KEY (`journal_id`) REFERENCES `accounting_journal` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `treasury_cashregister`
--

DROP TABLE IF EXISTS `treasury_cashregister`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treasury_cashregister` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `name` varchar(120) NOT NULL,
  `location` varchar(180) NOT NULL,
  `currency` varchar(3) NOT NULL,
  `is_default_for_receipts` tinyint(1) NOT NULL,
  `is_default_for_payments` tinyint(1) NOT NULL,
  `active` tinyint(1) NOT NULL,
  `notes` longtext NOT NULL,
  `accounting_account_id` bigint(20) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `journal_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_cash_register_company_name` (`company_id`,`name`),
  KEY `treasury_cashregiste_accounting_account_i_eb9ace0d_fk_accountin` (`accounting_account_id`),
  KEY `treasury_cashregiste_journal_id_1c4b2731_fk_accountin` (`journal_id`),
  KEY `idx_cash_company_active` (`company_id`,`active`),
  CONSTRAINT `treasury_cashregiste_accounting_account_i_eb9ace0d_fk_accountin` FOREIGN KEY (`accounting_account_id`) REFERENCES `accounting_account` (`id`),
  CONSTRAINT `treasury_cashregiste_journal_id_1c4b2731_fk_accountin` FOREIGN KEY (`journal_id`) REFERENCES `accounting_journal` (`id`),
  CONSTRAINT `treasury_cashregister_company_id_b75e5d0a_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `treasury_purchasepayment`
--

DROP TABLE IF EXISTS `treasury_purchasepayment`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treasury_purchasepayment` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `number` varchar(40) NOT NULL,
  `payment_date` date NOT NULL,
  `amount` decimal(14,2) NOT NULL,
  `payment_method` varchar(20) NOT NULL,
  `reference` varchar(120) NOT NULL,
  `notes` longtext NOT NULL,
  `status` varchar(12) NOT NULL,
  `bank_account_id` bigint(20) DEFAULT NULL,
  `cash_register_id` bigint(20) DEFAULT NULL,
  `company_id` bigint(20) NOT NULL,
  `created_by_id` bigint(20) DEFAULT NULL,
  `journal_entry_id` bigint(20) DEFAULT NULL,
  `reversal_entry_id` bigint(20) DEFAULT NULL,
  `supplier_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_purchase_payment_company_number` (`company_id`,`number`),
  KEY `treasury_purchasepay_bank_account_id_4d785f61_fk_treasury_` (`bank_account_id`),
  KEY `treasury_purchasepay_cash_register_id_b7b38419_fk_treasury_` (`cash_register_id`),
  KEY `treasury_purchasepay_created_by_id_8e3d4287_fk_accounts_` (`created_by_id`),
  KEY `treasury_purchasepay_journal_entry_id_b709d2eb_fk_accountin` (`journal_entry_id`),
  KEY `treasury_purchasepay_reversal_entry_id_bc58b9e1_fk_accountin` (`reversal_entry_id`),
  KEY `treasury_purchasepay_supplier_id_2f6631d5_fk_contacts_` (`supplier_id`),
  KEY `idx_purchase_pay_company_date` (`company_id`,`payment_date`),
  KEY `idx_ppay_comp_status` (`company_id`,`status`),
  KEY `idx_ppay_comp_supp` (`company_id`,`supplier_id`),
  CONSTRAINT `treasury_purchasepay_bank_account_id_4d785f61_fk_treasury_` FOREIGN KEY (`bank_account_id`) REFERENCES `treasury_bankaccount` (`id`),
  CONSTRAINT `treasury_purchasepay_cash_register_id_b7b38419_fk_treasury_` FOREIGN KEY (`cash_register_id`) REFERENCES `treasury_cashregister` (`id`),
  CONSTRAINT `treasury_purchasepay_company_id_17f7c3ba_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `treasury_purchasepay_created_by_id_8e3d4287_fk_accounts_` FOREIGN KEY (`created_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `treasury_purchasepay_journal_entry_id_b709d2eb_fk_accountin` FOREIGN KEY (`journal_entry_id`) REFERENCES `accounting_journalentry` (`id`),
  CONSTRAINT `treasury_purchasepay_reversal_entry_id_bc58b9e1_fk_accountin` FOREIGN KEY (`reversal_entry_id`) REFERENCES `accounting_journalentry` (`id`),
  CONSTRAINT `treasury_purchasepay_supplier_id_2f6631d5_fk_contacts_` FOREIGN KEY (`supplier_id`) REFERENCES `contacts_contact` (`id`),
  CONSTRAINT `ck_purchase_payment_amount_positive` CHECK (`amount` > 0)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `treasury_purchasepaymentallocation`
--

DROP TABLE IF EXISTS `treasury_purchasepaymentallocation`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treasury_purchasepaymentallocation` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `amount` decimal(14,2) NOT NULL,
  `application_entry_id` bigint(20) DEFAULT NULL,
  `due_date_id` bigint(20) NOT NULL,
  `payment_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_ppay_alloc_payment_due` (`payment_id`,`due_date_id`),
  KEY `treasury_purchasepay_application_entry_id_97cabdd5_fk_accountin` (`application_entry_id`),
  KEY `idx_ppay_alloc_due` (`due_date_id`),
  CONSTRAINT `treasury_purchasepay_application_entry_id_97cabdd5_fk_accountin` FOREIGN KEY (`application_entry_id`) REFERENCES `accounting_journalentry` (`id`),
  CONSTRAINT `treasury_purchasepay_due_date_id_ad2b6609_fk_purchases` FOREIGN KEY (`due_date_id`) REFERENCES `purchases_purchaseduedate` (`id`),
  CONSTRAINT `treasury_purchasepay_payment_id_8114bdcb_fk_treasury_` FOREIGN KEY (`payment_id`) REFERENCES `treasury_purchasepayment` (`id`),
  CONSTRAINT `ck_ppay_alloc_amount_positive` CHECK (`amount` > 0)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `treasury_purchasepaymentsequence`
--

DROP TABLE IF EXISTS `treasury_purchasepaymentsequence`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treasury_purchasepaymentsequence` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `year` smallint(5) unsigned NOT NULL CHECK (`year` >= 0),
  `prefix` varchar(12) NOT NULL,
  `next_number` int(10) unsigned NOT NULL CHECK (`next_number` >= 0),
  `padding` smallint(5) unsigned NOT NULL CHECK (`padding` >= 0),
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_purchase_payment_seq_company_year` (`company_id`,`year`),
  CONSTRAINT `treasury_purchasepay_company_id_f7016ea0_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `treasury_salespayment`
--

DROP TABLE IF EXISTS `treasury_salespayment`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treasury_salespayment` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `number` varchar(40) NOT NULL,
  `payment_date` date NOT NULL,
  `amount` decimal(14,2) NOT NULL,
  `payment_method` varchar(20) NOT NULL,
  `reference` varchar(120) NOT NULL,
  `notes` longtext NOT NULL,
  `status` varchar(12) NOT NULL,
  `bank_account_id` bigint(20) DEFAULT NULL,
  `cash_register_id` bigint(20) DEFAULT NULL,
  `company_id` bigint(20) NOT NULL,
  `created_by_id` bigint(20) DEFAULT NULL,
  `customer_id` bigint(20) NOT NULL,
  `journal_entry_id` bigint(20) DEFAULT NULL,
  `reversal_entry_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_sales_payment_company_number` (`company_id`,`number`),
  KEY `idx_sales_pay_company_date` (`company_id`,`payment_date`),
  KEY `idx_sales_pay_company_status` (`company_id`,`status`),
  KEY `idx_sales_pay_company_customer` (`company_id`,`customer_id`),
  KEY `treasury_salespaymen_bank_account_id_7ae1a1ca_fk_treasury_` (`bank_account_id`),
  KEY `treasury_salespaymen_cash_register_id_f7789de8_fk_treasury_` (`cash_register_id`),
  KEY `treasury_salespayment_created_by_id_9db579b3_fk_accounts_user_id` (`created_by_id`),
  KEY `treasury_salespaymen_customer_id_1c3df37b_fk_contacts_` (`customer_id`),
  KEY `treasury_salespaymen_journal_entry_id_d02a71f0_fk_accountin` (`journal_entry_id`),
  KEY `treasury_salespaymen_reversal_entry_id_5978c17a_fk_accountin` (`reversal_entry_id`),
  CONSTRAINT `treasury_salespaymen_bank_account_id_7ae1a1ca_fk_treasury_` FOREIGN KEY (`bank_account_id`) REFERENCES `treasury_bankaccount` (`id`),
  CONSTRAINT `treasury_salespaymen_cash_register_id_f7789de8_fk_treasury_` FOREIGN KEY (`cash_register_id`) REFERENCES `treasury_cashregister` (`id`),
  CONSTRAINT `treasury_salespaymen_customer_id_1c3df37b_fk_contacts_` FOREIGN KEY (`customer_id`) REFERENCES `contacts_contact` (`id`),
  CONSTRAINT `treasury_salespaymen_journal_entry_id_d02a71f0_fk_accountin` FOREIGN KEY (`journal_entry_id`) REFERENCES `accounting_journalentry` (`id`),
  CONSTRAINT `treasury_salespaymen_reversal_entry_id_5978c17a_fk_accountin` FOREIGN KEY (`reversal_entry_id`) REFERENCES `accounting_journalentry` (`id`),
  CONSTRAINT `treasury_salespayment_company_id_4eb73385_fk_accounts_company_id` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`),
  CONSTRAINT `treasury_salespayment_created_by_id_9db579b3_fk_accounts_user_id` FOREIGN KEY (`created_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `ck_sales_payment_amount_positive` CHECK (`amount` > 0)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `treasury_salespaymentallocation`
--

DROP TABLE IF EXISTS `treasury_salespaymentallocation`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treasury_salespaymentallocation` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `amount` decimal(14,2) NOT NULL,
  `application_entry_id` bigint(20) DEFAULT NULL,
  `due_date_id` bigint(20) NOT NULL,
  `payment_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_sales_pay_alloc_payment_due` (`payment_id`,`due_date_id`),
  KEY `idx_sales_pay_alloc_due` (`due_date_id`),
  KEY `treasury_salespaymen_application_entry_id_e19cd5cf_fk_accountin` (`application_entry_id`),
  CONSTRAINT `treasury_salespaymen_application_entry_id_e19cd5cf_fk_accountin` FOREIGN KEY (`application_entry_id`) REFERENCES `accounting_journalentry` (`id`),
  CONSTRAINT `treasury_salespaymen_due_date_id_114d3508_fk_sales_sal` FOREIGN KEY (`due_date_id`) REFERENCES `sales_salesduedate` (`id`),
  CONSTRAINT `treasury_salespaymen_payment_id_662a2117_fk_treasury_` FOREIGN KEY (`payment_id`) REFERENCES `treasury_salespayment` (`id`),
  CONSTRAINT `ck_sales_pay_alloc_amount_positive` CHECK (`amount` > 0)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `treasury_salespaymentsequence`
--

DROP TABLE IF EXISTS `treasury_salespaymentsequence`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treasury_salespaymentsequence` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `year` smallint(5) unsigned NOT NULL CHECK (`year` >= 0),
  `prefix` varchar(12) NOT NULL,
  `next_number` int(10) unsigned NOT NULL CHECK (`next_number` >= 0),
  `padding` smallint(5) unsigned NOT NULL CHECK (`padding` >= 0),
  `active` tinyint(1) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_sales_payment_seq_company_year` (`company_id`,`year`),
  CONSTRAINT `treasury_salespaymen_company_id_001764f1_fk_accounts_` FOREIGN KEY (`company_id`) REFERENCES `accounts_company` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

-- Dump completed on 2026-12-17 19:22:08
